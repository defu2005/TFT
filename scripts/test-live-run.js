// Smoke nguồn standalone. Không đọc client TFT trên Windows và không chứng minh client đó chạy.
// Log quyết định nằm trong thư mục tạm riêng, bị xóa sau test. Quá hạn thì fail.
import assert from "node:assert/strict"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import test from "node:test"
import { createApp } from "../src/app.js"

const TIMEOUT_MS = 5_000

function underTmp(filePath) {
  const root = path.resolve(os.tmpdir())
  const target = path.resolve(filePath)
  const prefix = root.endsWith(path.sep) ? root : root + path.sep
  return target === root || target.startsWith(prefix)
}

test("standalone smoke ghi một quyết định vào thư mục tạm rồi dọn", { timeout: 10_000 }, async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tft-live-smoke-"))
  const logPath = path.join(dir, "decisions.jsonl")
  const absent = path.join(dir, "absent")
  let coach
  try {
    const record = await new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        reject(new Error(`standalone smoke quá ${TIMEOUT_MS}ms`))
      }, TIMEOUT_MS)
      const app = createApp(
        {
          source: "standalone",
          logPath,
          intervalMs: 50,
          standaloneOptions: {
            eogPath: `${absent}.eog.json`,
            logPath: `${absent}.tft.log`,
            extractedPath: `${absent}.extracted.jsonl`,
            hudPath: `${absent}.hud.json`,
          },
        },
        {
          onTick(next) {
            clearTimeout(timer)
            coach.stop()
            resolve(next)
          },
          onError(error) {
            clearTimeout(timer)
            coach.stop()
            reject(error instanceof Error ? error : new Error(String(error)))
          },
        },
      )
      coach = app.coach
      coach.start()
    })

    assert.equal(record.sourceKind, "standalone")
    assert.equal(record.decision.action, "hold")
    assert.equal(record.state.hudGoldUnknown, true)
    assert.equal(record.state.hudLevelUnknown, true)
    assert.match(record.reason.text, /thiếu trường từ nguồn:/)
    for (const field of ["snapshot", "shop", "gold", "level", "hp", "stage"]) {
      assert.match(record.reason.text, new RegExp(`\\b${field}\\b`))
    }
    assert.ok(underTmp(logPath))

    const lines = fs.readFileSync(logPath, "utf8").trim().split(/\n/).filter(Boolean)
    assert.equal(lines.length, 1)
    const logged = JSON.parse(lines[0])
    assert.equal(logged.sourceKind, "standalone")
    assert.equal(logged.decision.action, "hold")
    assert.match(logged.reason.text, /snapshot/)
  } finally {
    coach?.stop()
    fs.rmSync(dir, { recursive: true, force: true })
  }
  assert.equal(fs.existsSync(dir), false)
})
