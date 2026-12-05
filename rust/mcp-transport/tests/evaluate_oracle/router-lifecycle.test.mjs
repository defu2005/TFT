import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { createInterface } from "node:readline"
import { test } from "node:test"
import { setTimeout as delay } from "node:timers/promises"
import { fileURLToPath } from "node:url"

const router = fileURLToPath(new URL("./router.mjs", import.meta.url))
const stub = fileURLToPath(new URL("./lifecycle-stub.mjs", import.meta.url))

function pid(dir, name) {
  const path = join(dir, `${name}.pid`)
  return existsSync(path) ? Number(readFileSync(path, "utf8")) : null
}

function isAlive(pid) {
  try {
    return process.kill(pid, 0)
  } catch (error) {
    if (error.code === "ESRCH") return false
    throw error
  }
}

async function waitFor(predicate, description) {
  const deadline = performance.now() + 8000
  while (!predicate()) {
    assert.ok(performance.now() < deadline, `timed out waiting for ${description}`)
    await delay(15)
  }
}

function start(t, options = {}) {
  const dir = mkdtempSync(join(tmpdir(), "tft-router-lifecycle-"))
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !/^TFT_/i.test(key)))
  const child = spawn(process.execPath, [router], {
    stdio: ["pipe", "pipe", "pipe"],
    env: {
      ...env, TFT_SOURCE: "replay", TFT_TEST_NODE_ENTRY: stub, TFT_TEST_TRACE_ENTRY: stub,
      TFT_TEST_PID_DIR: dir, TFT_TEST_REQUEST_MS: "1500", TFT_TEST_DRAIN_MS: "400", ...options,
    },
  })
  child.stdin.on("error", () => {})
  const closed = new Promise(resolve => child.once("close", resolve))
  const frames = []
  const responseTimes = new Map()
  const traceNames = () => readdirSync(dir).filter(name => /^trace-\d+\.pid$/.test(name)).map(name => name.slice(0, -4))
  let stderr = ""
  let complete = false
  child.stderr.setEncoding("utf8").on("data", text => { stderr += text })
  createInterface({ input: child.stdout }).on("line", line => {
    const frame = JSON.parse(line)
    frames.push(frame)
    if (!responseTimes.has(frame.id)) responseTimes.set(frame.id, performance.now())
  })
  t.after(async () => {
    if (!complete) {
      child.kill("SIGKILL")
      for (const name of readdirSync(dir).filter(name => name.endsWith(".pid"))) {
        const owned = Number(readFileSync(join(dir, name), "utf8"))
        try { process.kill(owned, "SIGKILL") } catch {}
      }
      await closed
    }
    rmSync(dir, { recursive: true, force: true })
  })

  async function assertExited(names, code) {
    await waitFor(() => child.exitCode !== null || child.signalCode !== null, "router exit")
    // Check PIDs before waiting for close. An orphan can keep inherited pipes open.
    for (const name of names) {
      const owned = pid(dir, name)
      assert.ok(owned, `missing PID for ${name}`)
      assert.throws(() => process.kill(owned, 0), { code: "ESRCH" }, `${name} child still running`)
    }
    assert.equal(await closed, code, stderr)
    complete = true
  }

  async function waitForChildExit(name) {
    const owned = pid(dir, name)
    assert.ok(owned, `missing PID for ${name}`)
    await waitFor(() => !isAlive(owned), `${name} child exit`)
    return performance.now()
  }

  return {
    send(id, method, params) {
      const sent = performance.now()
      child.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n")
      return sent
    },
    frames,
    async waitForResponse(id) {
      await waitFor(() => responseTimes.has(id), `response ${id}`)
      return responseTimes.get(id)
    },
    async waitForMarker(name) {
      await waitFor(() => existsSync(join(dir, name)), name)
      return performance.now()
    },
    hasMarker(name) { return existsSync(join(dir, name)) },
    mark(name) { writeFileSync(join(dir, name), "ready") },
    read(name) { return readFileSync(join(dir, name), "utf8") },
    traceNames,
    async waitForTraceCount(count) {
      await waitFor(() => traceNames().length >= count, `at least ${count} trace children`)
    },
    waitForChildExit,
    async waitForRecoveryClose(name) {
      await waitFor(() => stderr.includes(`Node ${pid(dir, name)} closed for recovery`), `${name} recovery close`)
      return waitForChildExit(name)
    },
    async finish(names) {
      child.stdin.end()
      await assertExited(names, 0)
    },
    async stopWithSignal(signal, code, names = ["trace", "node"]) {
      assert.ok(child.kill(signal), `could not send ${signal} to router PID`)
      await assertExited(names, code)
    },
    pid: name => pid(dir, name),
    get stderr() { return stderr },
  }
}

function requestError(id, message) {
  return { jsonrpc: "2.0", id, error: { code: -32603, message } }
}

function expectedNodeResult(id) {
  return { jsonrpc: "2.0", id, result: { content: [{ type: "text", text: "Node lifecycle stub" }] } }
}

const evaluate = {
  name: "tft_evaluate_state", arguments: { level: 7, gold: 20, hp: 80, stage: 4 },
}
const interest = { name: "tft_interest", arguments: { gold: 20 } }
const busy = id => requestError(id, "Test router is at its in-flight limit")

function cancel(session, requestId) {
  session.send(undefined, "notifications/cancelled", { requestId, reason: "test cancellation" })
}

const recovery = { TFT_TEST_BURST: "1", TFT_TEST_NODE_RECOVERY_GRACE_MS: "400", TFT_TEST_STICKY_NODE: "1" }
const initParams = {
  protocolVersion: "2025-11-25", capabilities: {}, clientInfo: { name: "recovery-probe", version: "1" },
}
const requiresInitialize = id => requestError(id, "Node backend requires initialize")

async function startReplacement(session, id = "init", name = "node-2") {
  session.send(id, "initialize", initParams)
  await session.waitForMarker(`${name}-initializing`)
}

async function retireOneCall(session) {
  session.send("stuck", "test/hold")
  await session.waitForMarker("node-burst-1")
  cancel(session, "stuck")
  await session.waitForRecoveryClose("node")
}

test("Node recovery keeps the same PID if a cancelled call replies within grace", async t => {
  const session = start(t, recovery)
  await session.waitForMarker("node.pid")
  const sent = session.send(0, "test/hold")
  await session.waitForMarker("node-burst-1")
  cancel(session, 0)
  await delay(Math.max(0, sent + 1550 - performance.now()))
  session.send(undefined, "test/release")
  await session.waitForResponse(undefined)
  await delay(Math.max(0, sent + 2050 - performance.now()))
  session.send("next", "ping")
  await session.waitForResponse("next")
  assert.ok(isAlive(session.pid("node")))
  assert.equal(session.hasMarker("node-draining"), false)
  await session.finish(["node"])
  assert.deepEqual(session.frames, [{ jsonrpc: "2.0", method: "test/released" }, expectedNodeResult("next")])
})

test("Node recovery reaps four retained slots and gates work on a new handshake", async t => {
  const session = start(t, recovery)
  await session.waitForMarker("node.pid")
  const sent = session.send(1, "test/hold")
  for (const id of ["1", 2, "2"]) session.send(id, "test/hold")
  await session.waitForMarker("node-burst-4")
  for (const id of [1, "1", 2, "2"]) cancel(session, id)
  session.send("full", "ping")
  await session.waitForResponse("full")
  const drained = await session.waitForMarker("node-draining")
  session.send("closing", "ping")
  await session.waitForResponse("closing")
  const exited = await session.waitForRecoveryClose("node")
  t.diagnostic(`cancelled slots=4, drain=${Math.round(drained - sent)}ms, old PID reaped=${Math.round(exited - sent)}ms`)
  assert.ok(drained - sent >= 1800 && exited - sent < 3100)
  session.send("disconnected", "ping")
  await session.waitForResponse("disconnected")
  await startReplacement(session)
  assert.notEqual(session.pid("node-2"), session.pid("node"))
  session.send("early", "ping")
  await session.waitForResponse("early")
  session.mark("node-2-init-ok")
  await session.waitForResponse("init")
  session.send("before-ack", "ping")
  await session.waitForResponse("before-ack")
  session.send(undefined, "notifications/initialized")
  session.send("next", "tools/call", { name: "tft_rules", arguments: {} })
  await session.waitForResponse("next")
  await session.finish(["node", "node-2"])
  assert.deepEqual(session.read("node-2-received").trim().split("\n").map(line => {
    const { id, method } = JSON.parse(line)
    return [id, method]
  }), [["init", "initialize"], [undefined, "notifications/initialized"], ["next", "tools/call"]])
  const initResult = { protocolVersion: "2025-11-25", serverInfo: { name: "stub", version: "1" }, capabilities: {} }
  assert.deepEqual(session.frames, [busy("full"), busy("closing"), requiresInitialize("disconnected"),
    requiresInitialize("early"), { jsonrpc: "2.0", id: "init", result: initResult },
    requiresInitialize("before-ack"), expectedNodeResult("next")])
})

test("Node recovery settles a peer once and leaves the independent Rust deadline intact", async t => {
  const session = start(t, recovery)
  await session.waitForMarker("node.pid")
  const sent = session.send("stuck", "test/hold")
  await session.waitForMarker("node-burst-1")
  cancel(session, "stuck")
  await delay(Math.max(0, sent + 1350 - performance.now()))
  const rustSent = session.send("rust", "tools/call", evaluate)
  session.send("peer", "test/hold")
  await session.waitForMarker("node-burst-2")
  await session.waitForTraceCount(1)
  await session.waitForResponse("peer")
  const rustElapsed = await session.waitForResponse("rust") - rustSent
  t.diagnostic(`independent Rust response after ${Math.round(rustElapsed)}ms`)
  assert.ok(rustElapsed >= 1350 && rustElapsed < 2300)
  await session.finish(["node", ...session.traceNames()])
  assert.doesNotMatch(session.stderr, /using Node/)
  assert.deepEqual(session.frames, [requestError("peer", "Node backend closed"), requestError("rust", "Request deadline exceeded")])
})

test("Node recovery reaps a failed initialize and admits a later explicit retry", async t => {
  const session = start(t, { ...recovery, TFT_TEST_REQUEST_MS: "900" })
  await retireOneCall(session)
  await startReplacement(session)
  session.mark("node-2-init-error")
  await session.waitForResponse("init")
  await session.waitForRecoveryClose("node-2")
  await startReplacement(session, "retry", "node-3")
  session.mark("node-3-init-ok")
  await session.waitForResponse("retry")
  session.send(undefined, "notifications/initialized")
  session.send("next", "ping")
  await session.waitForResponse("next")
  await session.finish(["node", "node-2", "node-3"])
  assert.deepEqual(session.frames.map(frame => frame.id), ["init", "retry", "next"])
  assert.deepEqual(session.frames[0], requestError("init", "stub initialize failed"))
  assert.deepEqual(session.frames[2], expectedNodeResult("next"))
})

test("Node recovery expires a successful initialize awaiting client acknowledgment", async t => {
  const session = start(t, { ...recovery, TFT_TEST_REQUEST_MS: "900" })
  await retireOneCall(session)
  await startReplacement(session)
  session.mark("node-2-init-ok")
  await session.waitForResponse("init")
  await session.waitForRecoveryClose("node-2")
  session.send(undefined, "notifications/initialized")
  session.send("late", "ping")
  await session.waitForResponse("late")
  await session.finish(["node", "node-2"])
  assert.equal(session.frames.length, 2)
  assert.equal(session.frames[0].result?.serverInfo.name, "stub")
  assert.deepEqual(session.frames[1], requiresInitialize("late"))
})

for (const end of ["initialize timeout", "EOF", "SIGTERM"]) {
  test(`Node recovery reaps a hung replacement on ${end}`, {
    skip: end === "SIGTERM" && process.platform === "win32" && "Windows PID signals do not exercise POSIX signal handlers",
  }, async t => {
    const session = start(t, { ...recovery, TFT_TEST_REQUEST_MS: "900" })
    const names = ["node", "node-2"]
    await retireOneCall(session)
    await startReplacement(session)
    if (end === "SIGTERM") {
      await session.stopWithSignal("SIGTERM", 143, names)
    } else {
      if (end === "initialize timeout") {
        await session.waitForResponse("init")
        await session.waitForChildExit("node-2")
      }
      await session.finish(names)
    }
    const message = { "initialize timeout": "Node backend timed out", EOF: "Router input closed before response", SIGTERM: "Router received SIGTERM" }[end]
    assert.deepEqual(session.frames, [requestError("init", message)])
  })
}

test("cancellation reaps the Rust CLI without fallback or a response", async t => {
  const session = start(t, { TFT_TEST_REQUEST_MS: "10000", TFT_TEST_HOLD_EVALUATE: "1" })
  session.send(0, "tools/call", evaluate)
  session.send("0", "test/hold")
  await session.waitForMarker("trace.pid")
  await session.waitForMarker("node-holding")
  cancel(session, 0)
  cancel(session, 0)
  session.send("release", "test/release")
  await session.waitForResponse("release")
  assert.equal(session.hasMarker("node-received-cancellation"), false)
  await session.waitForChildExit("trace")
  await session.finish(["trace", "node"])
  assert.equal(session.hasMarker("node-held-evaluate"), false)
  assert.doesNotMatch(session.stderr, /using Node/)
  assert.deepEqual(session.frames, [expectedNodeResult("0"), expectedNodeResult("release")])
})

test("cancellation of a Node fallback holds its slot until the late reply", async t => {
  const session = start(t, {
    TFT_TEST_BURST: "1", TFT_TEST_TRACE_MODE: "close", TFT_TEST_HOLD_EVALUATE: "1", TFT_TEST_REQUEST_MS: "10000",
  })
  session.send("7", "tools/call", evaluate)
  for (const id of [7, "a", "b"]) session.send(id, "test/hold")
  await session.waitForMarker("node-held-evaluate")
  await session.waitForMarker("node-burst-3")
  session.send(undefined, "notifications/cancelled", { requestId: "a", reason: 123 })
  cancel(session, "7")
  session.send("overflow", "ping")
  await session.waitForResponse("overflow")
  session.send(undefined, "test/release")
  await session.waitForResponse(undefined)
  cancel(session, 7)
  cancel(session, "future")
  session.send("7", "ping")
  session.send("future", "ping")
  await session.waitForResponse("future")
  await session.finish(["node", ...session.traceNames()])
  assert.equal(session.hasMarker("node-received-cancellation"), false)
  assert.deepEqual(session.frames, [
    busy("overflow"), ...[7, "a", "b"].map(expectedNodeResult),
    { jsonrpc: "2.0", method: "test/released" }, expectedNodeResult("future"),
  ])
})

test("EOF closes Node with a cancelled call still held", async t => {
  const session = start(t, { TFT_TEST_REQUEST_MS: "10000" })
  session.send("", "test/hold")
  await session.waitForMarker("node-holding")
  cancel(session, "")
  await session.finish(["node"])
  assert.equal(session.hasMarker("node-received-cancellation"), false)
  assert.deepEqual(session.frames, [])
})

test("a tools/call burst is bounded across both backends and drains at EOF", async t => {
  const session = start(t, { TFT_TEST_BURST: "1", TFT_TEST_REQUEST_MS: "10000" })
  const admitted = [1, "1", 2, "2"]
  const rejected = [3, "3", 4, "4", 5, "5", 6, "6"]
  for (const id of [...admitted, ...rejected, 1, "1", 3, "3"]) {
    session.send(id, "tools/call", typeof id === "number" ? evaluate : interest)
  }
  await Promise.all(rejected.map(id => session.waitForResponse(id)))
  await session.waitForTraceCount(2)
  await session.waitForMarker("node-burst-2")
  const traces = session.traceNames()
  assert.equal(traces.length, 2)
  for (const name of traces) assert.ok(process.kill(Number(name.slice("trace-".length)), 0))
  t.diagnostic(`${traces.length} live CLI children, 2 held Node calls, ${rejected.length} rejected calls`)
  await session.finish(["node", ...traces])
  assert.equal(session.traceNames().length, 2)
  assert.equal(session.hasMarker("node-burst-3"), false)
  assert.equal(session.frames.length, admitted.length + rejected.length)
  const responses = new Map(session.frames.map(frame => [frame.id, frame]))
  for (const id of rejected) assert.deepEqual(responses.get(id), busy(id))
  for (const id of admitted) assert.deepEqual(responses.get(id), requestError(id, "Router input closed before response"))
})

test("expired Node calls keep slots until late replies release them", async t => {
  const session = start(t, { TFT_TEST_BURST: "1" })
  const held = [10, "10", 11, "11"]
  for (const id of held) session.send(id, "tools/call", interest)
  await session.waitForMarker("node-burst-4")
  await Promise.all(held.map(id => session.waitForResponse(id)))
  session.send("still-full", "tools/call", interest)
  await session.waitForResponse("still-full")
  session.send(undefined, "test/release")
  await session.waitForResponse(undefined)
  session.send("still-full", "ping")
  session.send("recovered", "ping")
  await session.waitForResponse("recovered")
  await session.finish(["node"])
  assert.equal(session.hasMarker("node-burst-5"), false)
  const timedOut = new Map(session.frames.slice(0, held.length).map(frame => [frame.id, frame]))
  for (const id of held) assert.deepEqual(timedOut.get(id), requestError(id, "Node backend timed out"))
  assert.deepEqual(session.frames.slice(held.length), [
    busy("still-full"),
    { jsonrpc: "2.0", method: "test/released" },
    expectedNodeResult("recovered"),
  ])
})

test("Node closes with pending requests and responds once per ID with an error", async t => {
  const session = start(t, { TFT_TEST_REQUEST_MS: "10000" })
  session.send("held", "test/hold")
  await session.waitForMarker("node-holding")
  session.send("close", "test/close")
  await session.waitForResponse("close")
  session.send("after", "ping")
  await session.waitForResponse("after")
  await session.finish(["node"])
  assert.deepEqual(session.frames, ["held", "close", "after"].map(id => requestError(id, "Node backend closed")))
})

test("Node timeout returns once and discards a late backend response", async t => {
  const session = start(t)
  session.send(12, "test/hold")
  await session.waitForMarker("node-holding")
  await session.waitForResponse(12)
  session.send(13, "test/release")
  await session.waitForResponse(13)
  await session.finish(["node"])
  assert.deepEqual(session.frames, [requestError(12, "Node backend timed out"), expectedNodeResult(13)])
})

test("a Rust CLI that exits early is reaped and uses Node fallback once", async t => {
  const session = start(t, { TFT_TEST_TRACE_MODE: "close" })
  session.send("evaluate", "tools/call", evaluate)
  await session.waitForResponse("evaluate")
  await session.finish(["node", "trace"])
  assert.match(session.stderr, /adapter failed, using Node "evaluate"/)
  assert.deepEqual(session.frames, [expectedNodeResult("evaluate")])
})

test("the fallback gets only the remaining request deadline and drops a late reply", async t => {
  const budget = 2400
  const rustBudget = 1500
  const session = start(t, {
    TFT_TEST_REQUEST_MS: String(budget), TFT_TEST_TRACE_MODE: "gated-close", TFT_TEST_HOLD_EVALUATE: "1",
  })
  await session.waitForMarker("node.pid")
  const sent = session.send("evaluate", "tools/call", evaluate)
  await session.waitForMarker("trace-waiting")
  await delay(Math.max(0, sent + rustBudget - performance.now()))
  session.mark("trace-release")
  const nodeStarted = await session.waitForMarker("node-held-evaluate")
  const answered = await session.waitForResponse("evaluate")
  const elapsed = Math.round(answered - sent)
  const nodeWait = Math.round(answered - nodeStarted)
  t.diagnostic(`budget=${budget}ms rust-to-fallback=${Math.round(nodeStarted - sent)}ms node-wait=${nodeWait}ms total=${elapsed}ms`)
  assert.ok(elapsed >= budget - 200 && elapsed < budget + 800, `total ${elapsed}ms, budget ${budget}ms`)
  assert.ok(nodeWait >= 0 && nodeWait < budget - 500, `Node waited ${nodeWait}ms against budget ${budget}ms`)
  session.send("release", "test/release")
  await session.waitForResponse("release")
  await session.finish(["node", "trace"])
  assert.deepEqual(session.frames, [requestError("evaluate", "Request deadline exceeded"), expectedNodeResult("release")])
})

test("a hung Rust CLI is reaped without opening Node fallback when the deadline expires", async t => {
  const budget = 1500
  const session = start(t, { TFT_TEST_REQUEST_MS: String(budget), TFT_TEST_HOLD_EVALUATE: "1" })
  await session.waitForMarker("node.pid")
  const sent = session.send("evaluate", "tools/call", evaluate)
  await session.waitForMarker("trace.pid")
  const answered = await session.waitForResponse("evaluate")
  const elapsed = Math.round(answered - sent)
  t.diagnostic(`budget=${budget}ms total=${elapsed}ms`)
  assert.ok(elapsed >= budget - 200 && elapsed < budget + 800, `total ${elapsed}ms, budget ${budget}ms`)
  await session.finish(["node", "trace"])
  assert.equal(session.hasMarker("node-held-evaluate"), false)
  assert.doesNotMatch(session.stderr, /adapter failed, using Node/)
  assert.deepEqual(session.frames, [requestError("evaluate", "Request deadline exceeded")])
})

test("client EOF cancels both pending backends after the drain deadline", async t => {
  const session = start(t, { TFT_TEST_REQUEST_MS: "10000" })
  session.send("held", "test/hold")
  session.send("evaluate", "tools/call", evaluate)
  await session.waitForMarker("node-holding")
  await session.waitForMarker("trace.pid")
  await session.finish(["node", "trace"])
  assert.deepEqual(session.frames, ["held", "evaluate"].map(id => requestError(id, "Router input closed before response")))
  assert.doesNotMatch(session.stderr, /using Node/)
})

for (const [signal, code] of [["SIGTERM", 143], ["SIGINT", 130]]) {
  test(`${signal} sent to the router PID cancels requests and reaps both children`, {
    skip: process.platform === "win32" && "Windows PID signals do not exercise POSIX signal handlers",
  }, async t => {
    const session = start(t, { TFT_TEST_REQUEST_MS: "10000" })
    session.send("held", "test/hold")
    session.send("evaluate", "tools/call", evaluate)
    await session.waitForMarker("node-holding")
    await session.waitForMarker("trace.pid")
    await session.stopWithSignal(signal, code)
    assert.deepEqual(session.frames, ["held", "evaluate"].map(id => requestError(id, `Router received ${signal}`)))
    assert.doesNotMatch(session.stderr, /using Node/)
  })
}
