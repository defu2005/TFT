#!/usr/bin/env node
// Test-only, one-card producer. This process has no input adapter.
import { spawn } from "node:child_process"
import fs from "node:fs"
import { createInterface } from "node:readline"
import { fileURLToPath } from "node:url"
import { parseArgs } from "node:util"
import { createHudRollDecider } from "../src/replay/realtimeReplay.js"
import { runtimeObservation } from "../src/replay/runtimeObservation.js"

const TTL = 250
const natural = n => Number.isSafeInteger(n) && n >= 0
const pair = (value, check) => Array.isArray(value) && value.length === 2 && value.every(check)
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

export function buySmoke({ mode, window, decide, now = Date.now, send, render }) {
  let armed = false, previous, pending, released, last, revision = 0, shopVersion = 0, stop
  function close(reason, at = last?.observation.at) {
    if (stop) return stop
    stop = reason
    const card = released ?? pending?.card
    if (card) {
      const emittedAtMs = now()
      const event = { type: "invalidate", reason, at, source: card.source, streamId: card.streamId,
        suggestionFrame: card.at.frame,
        stateRevision: card.stateRevision, shopVersion, emittedAtMs,
        emittedAtMediaMs: card.emittedAtMediaMs + emittedAtMs - card.emittedAtMs }
      render(event)
      if (released && reason !== "runner_dry_run") send([event])
    }
    return stop
  }

  function tick() {
    if (pending) {
      const current = now()
      if (current < pending.card.emittedAtMs) close("capture_clock_adjusted")
      else if (current >= pending.deadline) close("stale_suggestion")
    }
    return stop
  }

  function frame(sample) {
    if (!armed || tick()) return
    const { source, streamId, frame, pts, timeBase, geometry, captureStartedAtMs, capturedAtMs } = sample
    const at = { frame, pts, timeBase }
    const real = mode === "windows"
    if ((real ? source !== "screen" : !["synthetic", "replay"].includes(source)) ||
        (!real && (captureStartedAtMs !== undefined || capturedAtMs !== undefined))) return close("invalid_provenance")
    if (typeof streamId !== "string" || !streamId.trim() || !natural(frame) || !natural(pts) ||
        !pair(timeBase, n => natural(n) && n > 0) ||
        !pair(geometry?.size, n => natural(n) && n > 0) || !pair(geometry?.origin, Number.isSafeInteger)) {
      return close("invalid_frame_identity")
    }
    if (real && (!window || !same(geometry.window, window) ||
        ![captureStartedAtMs, capturedAtMs].every(natural) ||
        captureStartedAtMs > capturedAtMs || capturedAtMs > now())) return close("window_or_clock_mismatch")
    const sourceKey = [source, streamId, timeBase, geometry]
    if (previous) {
      if (!same(sourceKey, previous.key)) return close("frame_source_changed", at)
      if (frame <= previous.frame || pts <= previous.pts) return close("duplicate_or_old_frame", at)
    }
    previous = { key: sourceKey, frame, pts }
    if (pending) return close("new_frame_before_ack", at)

    const scheduledAtMs = real ? captureStartedAtMs : now()
    const mediaTimeMs = pts * timeBase[0] * 1000 / timeBase[1]
    const hud = { ...sample.hud, ...at, mediaTimeMs, scheduledAtMs, captureStartedAtMs, capturedAtMs }
    const context = sample.context
    const observation = runtimeObservation(hud, context)
    const record = { type: "hud", capturedShopVersion: shopVersion, observation, source, streamId, geometry }
    if (now() >= scheduledAtMs + TTL) return close("stale_capture", at)
    if (!context?.eligible || context.view !== "self" || context.phase !== "planning" ||
        context.frame !== frame || context.pts !== pts) {
      if (released) close("context_changed", at)
      return
    }

    if (released) {
      const before = last.observation.shop[released.slot - 1]
      const after = observation.shop[released.slot - 1]
      if (after?.status === "observed" && !same(before, after)) {
        record.capturedShopVersion = ++shopVersion
        send([record])
        close("shop_changed", at)
      } else {
        send([record])
      }
      return
    }

    const decision = decide(hud)
    if (decision.type !== "suggestion" || decision.action !== "buy") return
    const emittedAtMs = now()
    const emittedAtMediaMs = mediaTimeMs + emittedAtMs - scheduledAtMs
    const lifetime = Math.min(TTL, decision.validUntilMediaMs - emittedAtMediaMs)
    if (!Number.isFinite(lifetime) || lifetime <= 0 || emittedAtMs >= scheduledAtMs + TTL) {
      return close("stale_suggestion", at)
    }
    const card = { ...decision, at, source, streamId, geometry, stateRevision: ++revision, shopVersion,
      emittedAtMs, emittedAtMediaMs, validUntilMediaMs: emittedAtMediaMs + lifetime }
    last = record
    pending = { card, record, deadline: Math.min(scheduledAtMs + TTL, emittedAtMs + lifetime) }
    render(card)
  }

  function ack(event) {
    if (!armed || tick() || !pending) return
    const { card, record } = pending
    if (event.type !== "suggestionWritten" || event.action !== card.action ||
        event.frame !== card.at.frame || event.pts !== card.at.pts ||
        event.stateRevision !== card.stateRevision || event.emittedAtMs !== card.emittedAtMs ||
        ![event.receivedAtMs, event.writtenAtMs].every(natural) ||
        event.receivedAtMs < card.emittedAtMs || event.writtenAtMs < event.receivedAtMs ||
        event.writtenAtMs > now()) return close("ack_identity_or_clock_mismatch")
    released = card
    pending = undefined
    send([record, card])
  }

  return {
    arm() {
      if (armed) return close("duplicate_armed")
      armed = true
    },
    captureStarted() {
      if (pending) close("new_frame_before_ack")
    },
    frame, ack, tick, close,
    get outcome() { return stop },
    get released() { return Boolean(released) },
  }
}

async function main() {
  const { values } = parseArgs({ options: {
    config: { type: "string" }, events: { type: "string" }, timings: { type: "string" },
    "runner-timeline": { type: "string" },
    fixture: { type: "string" }, "windows-read-only": { type: "boolean" },
  } })
  const { config, events, timings, fixture } = values
  const windows = Boolean(values["windows-read-only"])
  const timeline = values["runner-timeline"]
  if (!config || !events || !timings || windows === Boolean(fixture) || windows !== Boolean(timeline)) {
    throw Error("usage: produce-set19-buy-smoke.js --config FILE --events FILE --timings NEW.jsonl " +
      "(--fixture FILE | --windows-read-only --runner-timeline FILE)")
  }
  if (windows && process.platform !== "win32") throw Error("Windows capture requires Windows")
  const settings = JSON.parse(fs.readFileSync(config, "utf8").replace(/^\uFEFF/, ""))
  if (windows && (!natural(settings.window?.hwnd) || !settings.window.hwnd ||
      !natural(settings.window.pid) || !settings.window.pid || !/tft/i.test(settings.window.title ?? ""))) {
    throw Error("a pinned TFT window is required")
  }
  const decide = createHudRollDecider(settings.decision, { maxAgeMs: TTL })
  if (settings.decision.purchaseMode !== "visible_bench") throw Error("a visible-bench BUY config is required")
  if (fs.existsSync(timings)) throw Error("renderer timing path must be new")
  // Windows uses the empty file already opened by #70. A fixture always gets a separate, new output.
  const fd = fs.openSync(events, windows ? "r+" : "wx")
  let renderer, capture, source, timer
  try {
    if (fs.fstatSync(fd).size !== 0) throw Error("runner input must start empty")
    const arm = createInterface({ input: process.stdin, crlfDelay: Infinity })
    const { value: signal } = await arm[Symbol.asyncIterator]().next()
    arm.close()
    if (signal !== "ARMED") throw Error("expected ARMED from the runner")
    // Renderer writes an actual timing acknowledgement after its output callback.
    renderer = spawn(process.execPath, [fileURLToPath(new URL("./show-set19-suggestions.js", import.meta.url)),
      "--live-clock", "--timings", timings], { stdio: ["pipe", "inherit", "inherit"] })
    const gate = buySmoke({ mode: windows ? "windows" : "fixture", window: settings.window, decide,
      send: rows => fs.writeSync(fd, rows.map(row => JSON.stringify(row) + "\n").join(""), null, "utf8"),
      render: event => { if (!renderer.stdin.destroyed) renderer.stdin.write(JSON.stringify(event) + "\n") },
    })
    renderer.stdin.on("error", () => gate.close("renderer_closed"))
    renderer.on("error", () => gate.close("renderer_error"))
    renderer.on("exit", () => gate.close("renderer_closed"))
    gate.arm()
    if (windows) {
      capture = spawn("python", ["-B", fileURLToPath(new URL("./capture-set19-buy-smoke.py", import.meta.url)), config],
        { stdio: ["ignore", "pipe", "inherit"] })
      capture.on("error", () => gate.close("capture_error"))
      source = capture.stdout
    } else {
      source = fs.createReadStream(fixture)
    }
    const lines = createInterface({ input: source, crlfDelay: Infinity })
    const end = Date.now() + 8500 // runner waits ten seconds starting before ARMED
    let count = 0, eof = false
    lines.on("line", line => {
      try {
        const event = JSON.parse(line)
        if (event.type === "captureStarted" && windows) gate.captureStarted()
        else gate.frame(event)
      } catch {
        gate.close("invalid_capture_record")
      }
    })
    lines.on("error", () => gate.close("capture_error"))
    lines.on("close", () => { eof = true })
    while (!gate.outcome && Date.now() < end) {
      await new Promise(resolve => { timer = setTimeout(resolve, 5) })
      if (fs.existsSync(timings)) {
        const complete = fs.readFileSync(timings, "utf8").split("\n").slice(0, -1)
        while (count < complete.length) gate.ack(JSON.parse(complete[count++]))
      }
      gate.tick()
      if (windows && gate.released && fs.existsSync(timeline)) {
        const last = fs.readFileSync(timeline, "utf8").split("\n").at(-2)
        if (last) {
          const row = JSON.parse(last)
          if (row.type === "outcome") gate.close(row.outcome === "dry_run" ? "runner_dry_run" : "runner_stopped")
        }
      }
      if (eof && (windows || gate.released)) gate.close(windows ? "capture_ended" : "fixture_ended")
    }
    const outcome = gate.outcome ?? gate.close("producer_timeout")
    console.error(JSON.stringify({ outcome, released: gate.released, live: "NOT_RUN" }))
    if (!gate.released || !["fixture_ended", "shop_changed", "runner_dry_run"].includes(outcome)) process.exitCode = 1
  } finally {
    clearTimeout(timer)
    source?.destroy()
    capture?.kill()
    renderer?.stdin.end()
    fs.closeSync(fd)
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  main().catch(error => {
    console.error(`BUY producer: ${error.message}`)
    process.exitCode = 1
  })
}
