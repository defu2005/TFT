// Deterministic subprocesses for the router lifecycle tests only.
import { appendFileSync, existsSync, renameSync, writeFileSync } from "node:fs"
import { join } from "node:path"
import { createInterface } from "node:readline"
import { setTimeout as delay } from "node:timers/promises"

const trace = process.argv.includes("--explain-data")
const dir = process.env.TFT_TEST_PID_DIR
const burst = process.env.TFT_TEST_BURST === "1"
let nodeNumber = 1
const nodeName = () => nodeNumber === 1 ? "node" : `node-${nodeNumber}`
while (!trace && existsSync(join(dir, `${nodeName()}.pid`))) nodeNumber++
const pidFile = join(dir, trace ? (burst ? `trace-${process.pid}.pid` : "trace.pid") : `${nodeName()}.pid`)
writeFileSync(`${pidFile}.tmp`, String(process.pid))
renameSync(`${pidFile}.tmp`, pidFile)

if (trace) {
  process.stdin.resume()
  await new Promise(resolve => process.stdin.once("end", resolve))
  if (process.env.TFT_TEST_TRACE_MODE === "gated-close") {
    writeFileSync(join(dir, "trace-waiting"), "ready")
    while (!existsSync(join(dir, "trace-release"))) await delay(15)
    process.exit(23)
  }
  if (process.env.TFT_TEST_TRACE_MODE === "close") process.exit(23)
  setInterval(() => {}, 1000)
} else {
  const input = createInterface({ input: process.stdin })
  const held = []
  let received = 0
  const result = { content: [{ type: "text", text: "Node lifecycle stub" }] }
  const emit = (id, response) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id, ...response }) + "\n")
  const reply = id => emit(id, { result })
  for await (const line of input) {
    const frame = JSON.parse(line)
    if (nodeNumber > 1) appendFileSync(join(dir, `${nodeName()}-received`), `${line}\n`)
    if (nodeNumber > 1 && frame.method === "initialize") {
      writeFileSync(join(dir, `${nodeName()}-initializing`), "ready")
      const ok = join(dir, `${nodeName()}-init-ok`)
      const error = join(dir, `${nodeName()}-init-error`)
      while (!existsSync(ok) && !existsSync(error)) await delay(15)
      if (existsSync(error)) emit(frame.id, { error: { code: -32603, message: "stub initialize failed" } })
      else emit(frame.id, { result: { protocolVersion: "2025-11-25", serverInfo: { name: "stub", version: "1" }, capabilities: {} } })
    } else if (frame.method === "notifications/cancelled") {
      writeFileSync(join(dir, "node-received-cancellation"), "unexpected")
    } else if (frame.method === "test/hold" || (burst && frame.params?.name === "tft_interest")) {
      held.push(frame.id)
      writeFileSync(join(dir, "node-holding"), "ready")
      if (burst) writeFileSync(join(dir, `node-burst-${++received}`), "ready")
    } else if (process.env.TFT_TEST_HOLD_EVALUATE && frame.params?.name === "tft_evaluate_state") {
      held.push(frame.id)
      writeFileSync(join(dir, "node-held-evaluate"), "ready")
    } else if (frame.method === "test/close") {
      // Simulate a reply interrupted before a full JSON-RPC frame is written.
      await new Promise(resolve => process.stdout.write('{"jsonrpc":"2.0","id":"close","res', resolve))
      process.exit(29)
    } else {
      if (frame.method === "test/release") {
        for (const id of held.splice(0)) reply(id)
        if (burst && frame.id === undefined) {
          process.stdout.write('{"jsonrpc":"2.0","method":"test/released"}\n')
        }
      }
      if (frame.id !== undefined) reply(frame.id)
    }
  }
  if (nodeNumber === 1 && held.length && process.env.TFT_TEST_STICKY_NODE === "1") {
    writeFileSync(join(dir, "node-draining"), "ready")
    setInterval(() => {}, 1000)
  }
}
