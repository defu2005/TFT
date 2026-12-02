import { spawn } from "node:child_process"
import fs from "node:fs/promises"
import { createInterface } from "node:readline"
import { fileURLToPath } from "node:url"
import { parseArgs } from "node:util"
import { createHudRollDecider } from "../src/replay/realtimeReplay.js"

const emit = record => process.stdout.write(JSON.stringify(record) + "\n")

async function main() {
  const { values } = parseArgs({ options: {
    video: { type: "string" },
    profile: { type: "string" },
    config: { type: "string" },
    stride: { type: "string", default: "15" },
    "max-age-ms": { type: "string", default: "250" },
    "planning-clip": { type: "boolean" },
    "assume-bench-space": { type: "boolean" },
  } })
  const { video, profile, config, stride } = values
  if (!video || !profile || !config || !values["planning-clip"]) {
    throw Error("usage: node scripts/replay-set19-hud.js --video CLIP --profile PROFILE --config CONFIG --planning-clip [--assume-bench-space] [--stride N] [--max-age-ms MS]")
  }
  const maxAgeMs = Number(values["max-age-ms"])
  const decide = createHudRollDecider(JSON.parse(await fs.readFile(config, "utf8")), {
    assumeBenchSpace: values["assume-bench-space"], maxAgeMs,
  })
  const script = fileURLToPath(new URL("./read-set19-vod-hud.py", import.meta.url))
  const ocr = spawn("python3", [script, "--video", video, "--profile", profile, "--stride", stride], {
    stdio: ["ignore", "pipe", "inherit"],
    env: { OMP_THREAD_LIMIT: "1", ...process.env },
  })
  const exit = new Promise(resolve => {
    ocr.once("error", error => resolve(error))
    ocr.once("close", (code, signal) => resolve(code === 0 ? null : Error(`HUD reader ended with ${signal ?? code}`)))
  })
  let active = null
  let expiry = null
  let playbackStartMs = null
  const mediaNow = () => Date.now() - playbackStartMs
  function invalidate(reason, at, mediaTimeMs) {
    if (!active) return
    clearTimeout(expiry)
    emit({ type: "invalidate", reason, at, mediaTimeMs, emittedAtMediaMs: mediaNow(),
      suggestionFrame: active.frame })
    active = null
  }

  try {
    for await (const line of createInterface({ input: ocr.stdout, crlfDelay: Infinity })) {
      const hud = JSON.parse(line)
      playbackStartMs ??= hud.scheduledAtMs - hud.mediaTimeMs
      emit({ type: "hud", ...hud })
      const result = decide(hud)
      const shop = JSON.stringify([hud.stage, hud.round, hud.gold, hud.level, hud.shopSlots])
      if (active?.shop !== shop) invalidate("state_changed", result.at, result.mediaTimeMs)
      if (result.type === "abstain") {
        invalidate("hud_cannot_refresh_state", result.at, result.mediaTimeMs)
      } else {
        clearTimeout(expiry)
        active = { shop, frame: hud.frame }
        expiry = setTimeout(() => invalidate("state_expired", undefined, result.validUntilMediaMs),
          Math.max(0, Math.ceil(hud.scheduledAtMs + maxAgeMs - Date.now())))
      }
      emit({ ...result, emittedAtMediaMs: mediaNow() })
    }
    const error = await exit
    if (error) throw error
  } finally {
    invalidate("stream_ended")
    if (ocr.exitCode === null) ocr.kill()
  }
}

main().catch(error => {
  console.error(error.message)
  process.exitCode = 1
})
