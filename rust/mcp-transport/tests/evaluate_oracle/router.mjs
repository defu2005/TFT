// Test-only stdio router for replay. Production MCP does not use this entry point.
import { spawn } from "node:child_process"
import { createInterface } from "node:readline"
import { fileURLToPath } from "node:url"
import { CancelledNotificationSchema, ErrorCode, InitializeResultSchema, isJSONRPCNotification } from "@modelcontextprotocol/sdk/types.js"
import { renderReport, routeEvaluation } from "./adapter.mjs"

if (process.env.TFT_SOURCE !== "replay") throw new Error("test router requires TFT_SOURCE=replay")
const nodeEntry = process.env.TFT_TEST_NODE_ENTRY
  || fileURLToPath(new URL("../../../../src/mcp/server.js", import.meta.url))
const traceStub = process.env.TFT_TEST_TRACE_ENTRY
const binary = traceStub ? process.execPath : process.env.TFT_EVALUATE_TRACE_BIN
const maxInFlight = 4
const timeouts = {
  request: Number(process.env.TFT_TEST_REQUEST_MS ?? 5000),
  drain: Number(process.env.TFT_TEST_DRAIN_MS ?? 5000),
}
const recoveryGrace = Number(process.env.TFT_TEST_NODE_RECOVERY_GRACE_MS ?? -1)
if (!Number.isSafeInteger(recoveryGrace) || recoveryGrace < -1) throw new Error("invalid test Node recovery grace")
const group = {
  rules: process.env.TFT_RULES,
  profile: process.env.TFT_PROFILE_FILE,
  patch: process.env.TFT_PATCH,
}

function parseFrame(line) {
  try {
    return JSON.parse(line)
  } catch {
    return null
  }
}

function hasId(frame) {
  return typeof frame?.id === "string" || Number.isSafeInteger(frame?.id)
}

function isLocalCandidate(frame) {
  return frame.jsonrpc === "2.0" && frame.method === "tools/call"
    && frame.params?.name === "tft_evaluate_state"
    && Object.keys(frame).every(key => ["jsonrpc", "id", "method", "params"].includes(key))
    && Object.keys(frame.params).every(key => ["name", "arguments"].includes(key))
}

const input = createInterface({ input: process.stdin, crlfDelay: Infinity })
const pending = new Map()
const inFlight = new Map()
const seen = new Set()
const adapterTasks = new Set()
let node
let nodeClosed
let needsInitialize = false
let inputEnded = false
let outputOpen = true
let stopping = false
let aborting = false
let drainTimer
const { promise: finished, resolve: finish } = Promise.withResolvers()

function emit(line) {
  if (outputOpen) process.stdout.write(`${line}\n`)
}

function errorLine(id, message) {
  return JSON.stringify({ jsonrpc: "2.0", id, error: { code: ErrorCode.InternalError, message } })
}

function completeBackend(request) {
  clearTimeout(request.recoveryTimer)
  request.backend = undefined
  if (!pending.has(request.id)) inFlight.delete(request.id)
}

function settle(request, line) {
  if (pending.get(request.id) !== request) return
  pending.delete(request.id)
  // A timed-out or cancelled request can still occupy its backend.
  if (!request.backend) inFlight.delete(request.id)
  clearTimeout(request.timer)
  if (line !== undefined) emit(line)
  finishIfDrained()
}

function fail(request, message) {
  settle(request, errorLine(request.id, message))
}

function cancel(frame) {
  if (!isJSONRPCNotification(frame)) return
  const notification = CancelledNotificationSchema.safeParse(frame)
  if (!notification.success) return
  const { requestId, reason } = notification.data.params
  const request = pending.get(requestId)
  if (!request || request.method === "initialize") return
  settle(request)
  if (request.backend === "rust") request.controller.abort(reason)
  // Node's SDK can suppress a reply without stopping the tool handler.
  if (request.backend === node && node && recoveryGrace >= 0) armRecovery(request)
}

function armRecovery(request) {
  const remaining = request.deadline + recoveryGrace - performance.now()
  request.recoveryTimer = setTimeout(() => {
    if (stopping || inputEnded || !node || request.backend !== node || node.phase !== "ready") return
    if (performance.now() < request.deadline + recoveryGrace) {
      armRecovery(request)
      return
    }
    needsInitialize = true
    stopNode(node)
  }, Math.max(1, Math.ceil(remaining)))
}

function withinBudget(request) {
  if (pending.get(request.id) !== request) return false
  if (performance.now() < request.deadline) return true
  request.controller.abort()
  if (request.backend?.initializing === request) stopNode(request.backend)
  fail(request, request.local ? "Request deadline exceeded" : "Node backend timed out")
  return false
}

function armDeadline(request) {
  const remaining = Math.max(1, Math.ceil(request.deadline - performance.now()))
  request.timer = setTimeout(() => {
    if (withinBudget(request)) armDeadline(request)
  }, remaining)
}

function finishIfDrained() {
  if (!inputEnded || stopping || pending.size > 0) return
  stopping = true
  clearTimeout(drainTimer)
  if (node) stopNode(node)
  finish()
}

function abortSession(message) {
  if (aborting) return
  aborting = true
  stopping = true
  input.close()
  process.stdin.pause()
  clearTimeout(drainTimer)
  for (const request of pending.values()) {
    request.controller.abort()
    fail(request, message)
  }
  if (node) {
    clearTimeout(node.shutdownTimer)
    clearTimeout(node.handshakeTimer)
    node.child.kill("SIGKILL")
  }
  finish()
}

function stopNode(backend) {
  if (backend.phase === "closing") return
  backend.phase = "closing"
  clearTimeout(backend.handshakeTimer)
  backend.child.stdin.end()
  backend.shutdownTimer = setTimeout(() => backend.child.kill("SIGKILL"), timeouts.drain)
}

function startNode(phase) {
  const child = spawn(process.execPath, [nodeEntry], { stdio: ["pipe", "pipe", "inherit"] })
  const backend = { child, phase }
  node = backend
  nodeClosed = new Promise(resolve => child.once("close", resolve))
  child.on("error", () => stopNode(backend))
  child.stdin.on("error", () => stopNode(backend))
  child.once("close", () => closeNode(backend))
  createInterface({ input: child.stdout, crlfDelay: Infinity }).on("line", line => receiveNode(backend, line))
  return backend
}

function closeNode(backend) {
  backend.phase = "closing"
  clearTimeout(backend.shutdownTimer)
  clearTimeout(backend.handshakeTimer)
  node = undefined
  // Keep ownership until close, including for IDs already settled at the client.
  for (const request of inFlight.values()) {
    if (request.backend !== backend) continue
    const canRespond = withinBudget(request)
    completeBackend(request)
    if (canRespond) fail(request, "Node backend closed")
  }
  if (needsInitialize && !stopping) process.stderr.write(`test router: Node ${backend.child.pid} closed for recovery\n`)
}

function forward(line, request) {
  if (stopping || (request && !withinBudget(request))) return
  if (!node && needsInitialize && request?.method === "initialize" && !inputEnded) {
    const backend = startNode("initializing")
    backend.initializing = request
    request.backend = backend
    backend.child.stdin.write(`${line}\n`)
    return
  }
  if (node?.phase === "awaiting-initialized" && !request) {
    const frame = parseFrame(line)
    if (performance.now() >= node.initializeDeadline) {
      stopNode(node)
    } else if (frame?.method === "notifications/initialized" && isJSONRPCNotification(frame)) {
      clearTimeout(node.handshakeTimer)
      node.phase = "ready"
      needsInitialize = false
    }
  }
  if (node?.phase !== "ready") {
    if (request) fail(request, needsInitialize ? "Node backend requires initialize" : "Node backend closed")
    return
  }
  if (request) request.backend = node
  node.child.stdin.write(`${line}\n`)
}

async function evaluate(frame, line, request) {
  if (!withinBudget(request)) return
  request.backend = "rust"
  try {
    // The request timer cancels the CLI through the shared controller.
    const routed = await routeEvaluation(binary, group, {
      id: frame.id, arguments: frame.params.arguments,
    }, { signal: request.controller.signal, timeout: 0, prefix: traceStub ? [traceStub] : [] })
      .finally(() => completeBackend(request))
    if (!withinBudget(request)) return
    if (routed.route === "prototype") {
      const response = JSON.stringify(renderReport(frame.id, routed.report))
      if (!withinBudget(request)) return
      process.stderr.write(`test router: rust ${JSON.stringify(frame.id)}\n`)
      settle(request, response)
      return
    }
  } catch {
    if (!withinBudget(request)) return
    process.stderr.write(`test router: adapter failed, using Node ${JSON.stringify(frame.id)}\n`)
  }
  forward(line, request)
}

function receiveNode(backend, line) {
  if (aborting || node !== backend) return
  const frame = parseFrame(line)
  if (frame?.jsonrpc !== "2.0") return
  if (!hasId(frame)) {
    emit(line)
    return
  }
  const request = inFlight.get(frame.id)
  if (request?.backend !== backend || (!Object.hasOwn(frame, "result") && !Object.hasOwn(frame, "error"))) return
  const canRespond = withinBudget(request)
  completeBackend(request)
  if (!canRespond) return
  if (backend.initializing === request && backend.phase === "initializing") {
    backend.initializing = undefined
    if (Object.hasOwn(frame, "error")) {
      stopNode(backend)
    } else if (InitializeResultSchema.safeParse(frame.result).success) {
      backend.phase = "awaiting-initialized"
      backend.initializeDeadline = request.deadline
      backend.handshakeTimer = setTimeout(() => stopNode(backend), Math.max(1, Math.ceil(request.deadline - performance.now())))
    } else {
      stopNode(backend)
      fail(request, "Node backend returned an invalid initialize result")
      return
    }
  }
  settle(request, line)
}

startNode("ready")
input.on("line", line => {
  if (stopping) return
  const frame = parseFrame(line)
  if (frame?.method === "notifications/cancelled" && !Object.hasOwn(frame, "id")) {
    cancel(frame)
    return
  }
  if (!hasId(frame) || typeof frame.method !== "string") {
    forward(line)
    return
  }
  if (seen.has(frame.id)) return
  seen.add(frame.id)
  if (inFlight.size >= maxInFlight) {
    emit(errorLine(frame.id, "Test router is at its in-flight limit"))
    return
  }
  const request = {
    id: frame.id,
    method: frame.method,
    deadline: performance.now() + timeouts.request,
    local: isLocalCandidate(frame),
    controller: new AbortController(),
  }
  pending.set(frame.id, request)
  inFlight.set(frame.id, request)
  armDeadline(request)
  if (!request.local) {
    forward(line, request)
    return
  }
  const task = evaluate(frame, line, request)
  adapterTasks.add(task)
  task.then(() => adapterTasks.delete(task))
})
input.on("close", () => {
  inputEnded = true
  if (!stopping && pending.size > 0) {
    drainTimer = setTimeout(() => abortSession("Router input closed before response"), timeouts.drain)
  }
  finishIfDrained()
})
process.stdout.on("error", () => {
  outputOpen = false
  abortSession("Router output closed")
})

for (const [signal, code] of [["SIGTERM", 143], ["SIGINT", 130]]) {
  process.on(signal, () => {
    process.exitCode ??= code
    abortSession(`Router received ${signal}`)
  })
}

await finished
await nodeClosed
await Promise.all(adapterTasks)
