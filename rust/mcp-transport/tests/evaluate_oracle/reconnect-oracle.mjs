// Test-only fault injection. Compute with the Node oracle before withholding the reply.
import { appendFileSync } from "node:fs"
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js"

const registerTool = McpServer.prototype.registerTool
McpServer.prototype.registerTool = function (name, config, handler) {
  if (name !== "tft_interest") return registerTool.call(this, name, config, handler)
  return registerTool.call(this, name, config, async (args, extra) => {
    const result = await handler(args, extra)
    const execution = { pid: process.pid, gold: args.gold, interest: JSON.parse(result.content[0].text).interest }
    appendFileSync(process.env.TFT_RECONNECT_PROBE_LOG, `${JSON.stringify(execution)}\n`)
    if (args.gold === 71 || args.gold === 82) await new Promise(() => {})
    return result
  })
}

await import("../../../../src/mcp/server.js")
