import { spawn } from "node:child_process"
import fs from "node:fs/promises"
import { createInterface } from "node:readline"
import { fileURLToPath } from "node:url"
import { parseArgs } from "node:util"
import { createHudRollDecider } from "../src/replay/realtimeReplay.js"
import { ShopVersionGate } from "../src/replay/shopVersion.js"

const emit = record => process.stdout.write(JSON.stringify(record) + "\n")

async function* mergeLines(streams) {
  const iterators = streams.map(stream => createInterface({ input: stream, crlfDelay: Infinity })[Symbol.asyncIterator]())
  const pending = new Map(iterators.map((iterator, index) => [index, iterator.next()]))
  while (pending.size) {
    const result = await Promise.race([...pending].map(async ([index, promise]) => ({ index, result: await promise })))
    if (result.result.done) pending.delete(result.index)
    else {
      pending.set(result.index, iterators[result.index].next())
      yield { source: result.index, line: result.result.value }
    }
  }
}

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
  const detector = spawn("python3", [fileURLToPath(new URL("./detect-set19-shop.py", import.meta.url)),
    "--video", video, "--profile", profile], { stdio: ["ignore", "pipe", "inherit"] })
  const exit = new Promise(resolve => {
    ocr.once("error", error => resolve(error))
    ocr.once("close", (code, signal) => resolve(code === 0 ? null : Error(`HUD reader ended with ${signal ?? code}`)))
  })
  const detectorExit = new Promise(resolve => {
    detector.once("error", error => resolve(error))
    detector.once("close", (code, signal) => resolve(code === 0 ? null : Error(`shop detector ended with ${signal ?? code}`)))
  })
  let active = null
  let expiry = null
  let playbackStartMs = null
  const versionGate = new ShopVersionGate()
  const mediaNow = () => playbackStartMs === null ? null : Date.now() - playbackStartMs
  function invalidate(reason, at, mediaTimeMs, imageChange = null) {
    if (!active) return
    clearTimeout(expiry)
    emit({ type: "invalidate", reason, at: imageChange ? { frame: imageChange.frame, pts: imageChange.pts } : at,
      imageAt: imageChange && { frame: imageChange.frame, pts: imageChange.pts,
        timeBase: imageChange.timeBase, mediaTimeMs: imageChange.mediaTimeMs },
      mediaTimeMs, shopVersion: imageChange?.shopVersion ?? active.shopVersion,
      changedSlot: imageChange?.slot, detectedAtMs: imageChange?.detectedAtMs,
      emittedAtMs: Date.now(), emittedAtMediaMs: mediaNow(), suggestionFrame: active.frame })
    active = null
    versionGate.clearActive()
  }

  try {
    for await (const { source, line } of mergeLines([ocr.stdout, detector.stdout])) {
      if (source === 1) {
        const change = JSON.parse(line)
        versionGate.observe(change)
        invalidate("shop_changed", undefined, change.mediaTimeMs, change)
        emit({ type: "shopChange", shopVersion: versionGate.current, frame: change.frame, pts: change.pts,
          timeBase: change.timeBase, mediaTimeMs: change.mediaTimeMs,
          detectedAtMs: change.detectedAtMs, observedAtMs: Date.now(), slot: change.slot })
        continue
      }
      const hud = JSON.parse(line)
      playbackStartMs ??= hud.scheduledAtMs - hud.mediaTimeMs
      const captureVersion = versionGate.versionAt(hud.pts)
      if (!versionGate.accepts(hud.pts)) {
        emit({ type: "staleOcrDropped", frame: hud.frame, pts: hud.pts, capturedShopVersion: captureVersion,
          currentShopVersion: versionGate.current, mediaTimeMs: hud.mediaTimeMs, emittedAtMs: Date.now() })
        continue
      }
      emit({ type: "hud", ...hud, capturedShopVersion: captureVersion })
      const result = decide(hud)
      const shop = JSON.stringify([captureVersion, hud.stage, hud.round, hud.gold, hud.level, hud.shopSlots])
      if (active?.shop !== shop) invalidate("state_changed", result.at, result.mediaTimeMs)
      if (result.type === "abstain") {
        invalidate("hud_cannot_refresh_state", result.at, result.mediaTimeMs)
      } else {
        clearTimeout(expiry)
        active = { shop, frame: hud.frame, shopVersion: captureVersion }
        versionGate.activate(active)
        expiry = setTimeout(() => invalidate("state_expired", undefined, result.validUntilMediaMs),
          Math.max(0, Math.ceil(hud.scheduledAtMs + maxAgeMs - Date.now())))
      }
      emit({ ...result, shopVersion: captureVersion, emittedAtMediaMs: mediaNow() })
    }
    const error = await exit
    if (error) throw error
    const shopError = await detectorExit
    if (shopError) throw shopError
  } finally {
    invalidate("stream_ended")
    if (ocr.exitCode === null) ocr.kill()
    if (detector.exitCode === null) detector.kill()
  }
}

main().catch(error => {
  console.error(error.message)
  process.exitCode = 1
})
