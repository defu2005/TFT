import { createApp, errorLogger, loadConfig } from "./app.js"
import { createWebServer, parseWebConfig } from "./web/server.js"

// CLI entry: runs the tick loop and prints a line to stderr whenever the decision changes.
// stdout is left free; the MCP server (src/mcp/server.js) is a separate entry point.
const config = loadConfig()
let lastKey = null
let lastRecord = null

const { coach, source } = createApp(config, {
  onTick(record) {
    lastRecord = record
    const key = `${record.stateHash}|${record.decision.action}|${record.decision.slot}`
    if (key === lastKey) return
    lastKey = key
    const d = record.decision
    const line = [
      record.ts,
      `level=${record.state.hudLevelUnknown || record.state.level == null ? "?" : record.state.level}`,
      `gold=${record.state.hudGoldUnknown || record.state.gold == null ? "?" : record.state.gold}`,
      `hp=${record.state.hp}`,
      `stage=${record.state.stage}`,
      `action=${d.action}`,
      d.slot >= 0 ? `slot=${d.slot}` : null,
      `score=${d.score}`,
      `ms=${record.latencyMs}`,
      record.reason.text,
    ]
      .filter(Boolean)
      .join(" ")
    process.stderr.write(line + "\n")
  },
  onError: errorLogger((text) => process.stderr.write(text)),
})

process.stderr.write(`TFT coach (${source.kind}) ghi log vào ${config.logPath}\n`)

// Máy chủ chỉ đọc cho điện thoại. Chỉ bật khi đặt TFT_WEB_PORT; stdout vẫn để trống.
const webConfig = parseWebConfig(process.env)
let webServer = null
if (webConfig) {
  webServer = createWebServer({ getRecord: () => lastRecord })
  webServer.listen(webConfig.port, webConfig.host, () => {
    process.stderr.write(`Điện thoại mở: http://${webConfig.host}:${webConfig.port}/\n`)
  })
  webServer.on("error", (err) => {
    process.stderr.write(`Không mở được máy chủ web: ${err.message}\n`)
  })
}

coach.start()

process.on("SIGINT", () => {
  coach.stop()
  if (webServer) webServer.close()
  process.exit(0)
})
