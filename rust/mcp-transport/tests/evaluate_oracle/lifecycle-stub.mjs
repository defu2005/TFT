// Deterministic subprocesses for the router lifecycle tests only.
import { existsSync, renameSync, writeFileSync } from "node:fs"
import { join } from "node:path"
import { createInterface } from "node:readline"
import { setTimeout as delay } from "node:timers/promises"

const trace = process.argv.includes("--explain-data")
const dir = process.env.TFT_TEST_PID_DIR
const burst = process.env.TFT_TEST_BURST === "1"
const pidFile = join(dir, trace ? (burst ? `trace-${process.pid}.pid` : "trace.pid") : "node.pid")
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
  const reply = id => process.stdout.write(JSON.stringify({
    jsonrpc: "2.0", id, result: { content: [{ type: "text", text: "Node lifecycle stub" }] },
  }) + "\n")
  for await (const line of input) {
    const frame = JSON.parse(line)
    if (frame.method === "notifications/cancelled") {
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
}
