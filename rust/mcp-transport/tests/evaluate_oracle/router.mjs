// Test-only stdio router for replay. Every request outside the narrow default
// evaluate slice goes to the original Node server in the same session.
import { spawn } from "node:child_process"
import { once } from "node:events"
import { createInterface } from "node:readline"
import { fileURLToPath } from "node:url"
import { renderReport, routeEvaluation } from "./adapter.mjs"

if (process.env.TFT_SOURCE !== "replay") throw new Error("test router requires TFT_SOURCE=replay")
const nodeEntry = fileURLToPath(new URL("../../../../src/mcp/server.js", import.meta.url))
const binary = process.env.TFT_EVALUATE_TRACE_BIN
const group = {
  rules: process.env.TFT_RULES,
  profile: process.env.TFT_PROFILE_FILE,
  patch: process.env.TFT_PATCH,
}

function defaultEvaluateRequest(line) {
  let frame
  try {
    frame = JSON.parse(line)
  } catch {
    return null
  }

  const id = frame?.id
  if (frame?.jsonrpc !== "2.0" || frame.method !== "tools/call"
      || frame.params?.name !== "tft_evaluate_state"
      || (typeof id !== "string" && !Number.isSafeInteger(id))
      || !Object.keys(frame).every(key => ["jsonrpc", "id", "method", "params"].includes(key))
      || !Object.keys(frame.params).every(key => ["name", "arguments"].includes(key))) return null
  return frame
}

function localFrame(line) {
  const frame = defaultEvaluateRequest(line)
  if (!frame) return null
  try {
    const routed = routeEvaluation(binary, group, { id: frame.id, arguments: frame.params.arguments })
    if (routed.route === "prototype") {
      const response = renderReport(frame.id, routed.report)
      process.stderr.write(`test router: rust ${JSON.stringify(frame.id)}\n`)
      return response
    }
  } catch {
    // No result is emitted for a failed local evaluation. The original request
    // is evaluated once by Node, and its response is relayed by the same path.
    process.stderr.write(`test router: adapter failed, using Node ${JSON.stringify(frame.id)}\n`)
  }
  return null
}

const node = spawn(process.execPath, [nodeEntry], { stdio: ["pipe", "pipe", "inherit"] })
const closed = once(node, "close")
const input = createInterface({ input: process.stdin, crlfDelay: Infinity })
const output = createInterface({ input: node.stdout, crlfDelay: Infinity })
output.on("line", line => process.stdout.write(`${line}\n`))
try {
  for await (const line of input) {
    const response = localFrame(line)
    if (response) {
      process.stdout.write(`${JSON.stringify(response)}\n`)
    } else if (!node.stdin.write(`${line}\n`)) {
      await once(node.stdin, "drain")
    }
  }
  node.stdin.end()
  const [code] = await closed
  process.exitCode = code ?? 1
} catch (error) {
  node.kill()
  throw error
}
