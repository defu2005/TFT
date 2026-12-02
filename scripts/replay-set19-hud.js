import { spawn } from "node:child_process"
import fs from "node:fs/promises"
import { createInterface } from "node:readline"
import { fileURLToPath } from "node:url"
import { parseArgs } from "node:util"
import { createHudRollDecider } from "../src/replay/realtimeReplay.js"
import { ShopVersionGate } from "../src/replay/shopVersion.js"

export async function replayHud({ ocr, detector, decide, maxAgeMs, emit }) {
  const ready = new Map()
  let playbackStartMs = null
  let expiry = null
  const versionGate = new ShopVersionGate()
  const timing = () => {
    const emittedAtMs = Date.now()
    const emittedAtMediaMs = emittedAtMs - playbackStartMs
    return detector ? { emittedAtMs, emittedAtMediaMs } : { emittedAtMediaMs }
  }

  function invalidate(reason, at, mediaTimeMs, imageChange, active = versionGate.active) {
    if (!active) return
    clearTimeout(expiry)
    versionGate.clearActive()
    emit({ type: "invalidate", reason, at: imageChange ? { frame: imageChange.frame, pts: imageChange.pts } : at,
      imageAt: imageChange && { frame: imageChange.frame, pts: imageChange.pts,
        timeBase: imageChange.timeBase, mediaTimeMs: imageChange.mediaTimeMs },
      mediaTimeMs, ...(detector && { shopVersion: imageChange?.shopVersion ?? active.shopVersion }),
      changedSlot: imageChange?.slot, detectedAtMs: imageChange?.detectedAtMs,
      occlusionReason: reason === "shop_covered" ? imageChange.reason : undefined,
      ...timing(), suggestionFrame: active.frame })
  }

  function logDetectorEvent(event) {
    emit({ ...event, shopVersion: versionGate.current, observedAtMs: Date.now(), ...timing() })
  }

  function receiveDetectorEvent(event) {
    if (!Number.isFinite(event.pts) || !Number.isFinite(event.mediaTimeMs) ||
        !Number.isFinite(event.detectedAtMs) || event.detectedAtMs < playbackStartMs + event.mediaTimeMs) {
      throw Error("invalid or early shop detector event")
    }
    switch (event.type) {
      case "shopCovered": {
        const active = versionGate.cover()
        invalidate("shop_covered", undefined, event.mediaTimeMs, event, active)
        logDetectorEvent(event)
        break
      }
      case "shopVisible":
        versionGate.reveal(event.pts)
        logDetectorEvent(event)
        break
      case "shopChange": {
        const active = versionGate.observe(event)
        invalidate("shop_changed", undefined, event.mediaTimeMs, event, active)
        logDetectorEvent(event)
        if (event.reopened) {
          versionGate.reveal(event.pts)
          const { frame, pts, timeBase, mediaTimeMs, detectedAtMs } = event
          logDetectorEvent({ type: "shopVisible", frame, pts, timeBase, mediaTimeMs, detectedAtMs })
        }
        break
      }
      default:
        throw Error(`unknown shop detector event: ${event.type}`)
    }
  }

  function receive(worker, record) {
    if (record.type === "ready") {
      if (ready.has(worker)) throw Error("duplicate replay readiness")
      ready.set(worker, record)
      if (ready.size === 2) {
        const a = ready.get(ocr)
        const b = ready.get(detector)
        if (a.firstPts !== b.firstPts || a.timeBase[0] !== b.timeBase[0] || a.timeBase[1] !== b.timeBase[1]) {
          throw Error("OCR and shop detector disagree on the source clock")
        }
        playbackStartMs = Date.now() + 25
        emit({ type: "playbackStart", playbackStartMs, firstPts: a.firstPts, timeBase: a.timeBase })
        const start = JSON.stringify({ playbackStartMs }) + "\n"
        ocr.stdin.end(start)
        detector.stdin.end(start)
      }
      return
    }
    if (playbackStartMs === null) {
      if (detector) throw Error("replay output arrived before both workers were ready")
      playbackStartMs = record.scheduledAtMs - record.mediaTimeMs
    }
    if (worker === detector) {
      receiveDetectorEvent(record)
      return
    }
    const hud = record
    const captureVersion = versionGate.versionAt(hud.pts)
    const rejectionReason = versionGate.rejectionReason(hud.pts)
    if (rejectionReason) {
      emit({ type: "staleOcrDropped", reason: rejectionReason, frame: hud.frame, pts: hud.pts, capturedShopVersion: captureVersion,
        currentShopVersion: versionGate.current, mediaTimeMs: hud.mediaTimeMs, droppedFrames: hud.droppedFrames, ...timing() })
      return
    }
    emit({ type: "hud", ...hud, ...(detector && { capturedShopVersion: captureVersion }) })
    const result = decide(hud)
    const shop = JSON.stringify([captureVersion, hud.stage, hud.round, hud.gold, hud.level, hud.shopSlots, hud.benchFreeSlot])
    if (versionGate.active?.shop !== shop) invalidate("state_changed", result.at, result.mediaTimeMs)
    if (result.type === "abstain") {
      invalidate("hud_cannot_refresh_state", result.at, result.mediaTimeMs)
    } else {
      clearTimeout(expiry)
      versionGate.activate({ shop, frame: hud.frame, shopVersion: captureVersion })
      expiry = setTimeout(() => invalidate("state_expired", undefined, result.validUntilMediaMs),
        Math.max(0, Math.ceil(hud.scheduledAtMs + maxAgeMs - Date.now())))
    }
    emit({ ...result, ...(detector && { shopVersion: captureVersion }), ...timing() })
  }

  function consume(worker, name) {
    const lines = createInterface({ input: worker.stdout, crlfDelay: Infinity })
    return new Promise((resolve, reject) => {
      worker.once("error", reject)
      worker.stdin?.on("error", reject)
      lines.on("error", reject)
      lines.on("line", line => {
        try {
          receive(worker, JSON.parse(line))
        } catch (error) {
          lines.close()
          reject(error)
        }
      })
      worker.once("close", (code, signal) => {
        if (code !== 0) reject(Error(`${name} ended with ${signal ?? code}`))
        else if (detector && playbackStartMs === null) reject(Error(`${name} ended before playback started`))
        else resolve()
      })
    }).finally(() => lines.close())
  }

  try {
    const readers = [consume(ocr, "HUD reader")]
    if (detector) readers.push(consume(detector, "shop detector"))
    await Promise.all(readers)
  } finally {
    invalidate("stream_ended")
    for (const worker of [ocr, detector]) {
      if (worker?.exitCode === null && worker.signalCode === null) worker.kill()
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
    "rust-shop-guard": { type: "boolean", default: false },
  } })
  const { video, profile, config, stride, "rust-shop-guard": useRust } = values
  if (!video || !profile || !config || !values["planning-clip"]) {
    throw Error("usage: node scripts/replay-set19-hud.js --video CLIP --profile PROFILE --config CONFIG --planning-clip [--assume-bench-space] [--stride N] [--max-age-ms MS] [--rust-shop-guard]")
  }
  const maxAgeMs = Number(values["max-age-ms"])
  const decide = createHudRollDecider(JSON.parse(await fs.readFile(config, "utf8")), {
    assumeBenchSpace: values["assume-bench-space"], maxAgeMs,
  })
  const script = fileURLToPath(new URL("./read-set19-vod-hud.py", import.meta.url))
  const readerArgs = [script, "--video", video, "--profile", profile, "--stride", stride]
  if (useRust) readerArgs.push("--sync-playback")
  const ocr = spawn("python3", readerArgs, {
    stdio: [useRust ? "pipe" : "ignore", "pipe", "inherit"],
    env: { OMP_THREAD_LIMIT: "1", ...process.env },
  })
  const detector = useRust ? spawn("python3", [fileURLToPath(new URL("./detect-set19-shop.py", import.meta.url)),
    "--video", video, "--profile", profile, "--sync-playback"], { stdio: ["pipe", "pipe", "inherit"] }) : undefined
  await replayHud({ ocr, detector, decide, maxAgeMs,
    emit: record => process.stdout.write(JSON.stringify(record) + "\n") })
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  main().catch(error => {
    console.error(error.message)
    process.exitCode = 1
  })
}
