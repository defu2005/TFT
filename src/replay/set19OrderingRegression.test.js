import assert from "node:assert/strict"
import { spawn, spawnSync } from "node:child_process"
import { once } from "node:events"
import { existsSync, readFileSync } from "node:fs"
import { EventEmitter } from "node:events"
import { PassThrough } from "node:stream"
import test from "node:test"
import { fileURLToPath } from "node:url"

// Đối chứng chưa merge. Không copy mã từ nhánh đó vào diff này.
const REFERENCE = "64af37199ddce6e07b6d2dba0e2464a7d234e464"
const replayUrl = new URL("../../scripts/replay-set19-hud.js", import.meta.url)
const displayUrl = new URL("../../scripts/show-set19-suggestions.js", import.meta.url)
const rollConfigUrl = new URL("../data/fixtures/set19-live-roll/config.json", import.meta.url)
const demoUrl = new URL("../data/fixtures/set19-replay.demo.json", import.meta.url)
const missing = [replayUrl, displayUrl, rollConfigUrl, demoUrl]
  .map(url => fileURLToPath(url))
  .filter(path => !existsSync(path))
const skip = missing.length === 0 ? false
  : `Thiếu entry point replay Set 19 tại ${REFERENCE} (codex/set19-realtime-backlog). ` +
    `Không nhúng diff đó vào nhánh này. Thiếu: ${missing.join(", ")}`

const hud = {
  set: 19, patch: "19.1", hudDetected: true, gold: 49, hp: 82, level: 8, stage: 4, round: 5,
  xp: { current: 8, needed: 68 }, rerollPrice: 2,
  shopSlots: Array.from({ length: 5 }, (_, i) => ({ id: `champion-${i}`, cost: 3, price: 3 })),
}
const ownPlanning = { phase: "planning", view: "self", eligible: true,
  reason: "confirmed", evidence: ["capacity", "arena", "controls"] }
const scouting = { phase: "planning", view: "scouting", eligible: false,
  reason: "scouting", evidence: ["scouting"] }

function controlledWorker() {
  const worker = new EventEmitter()
  worker.stdout = new PassThrough()
  worker.stdin = new PassThrough()
  worker.exitCode = worker.signalCode = null
  worker.send = row => worker.stdout.write(JSON.stringify(row) + "\n")
  worker.finish = (code = 0) => {
    worker.exitCode = code
    worker.stdout.end()
    worker.emit("close", code)
  }
  worker.kill = () => worker.finish(1)
  return worker
}

function harness(replayHud, decide, { maxAgeMs = 250, autoContext = false } = {}) {
  const ocr = controlledWorker()
  const detector = controlledWorker()
  const rows = []
  let clock = Date.now()
  const now = () => clock
  const done = replayHud({
    ocr, detector, maxAgeMs, now, autoContext, decide, emit: row => rows.push(row),
  })
  const ready = { type: "ready", firstPts: 90000, timeBase: [1, 1000] }
  ocr.send(ready)
  detector.send(ready)
  const start = rows[0].playbackStartMs
  return {
    ocr, detector, rows, done,
    ocrAt(frame, mediaTimeMs, arrival, updates = {}) {
      clock = start + arrival
      ocr.send({ ...hud, frame, pts: 90000 + mediaTimeMs, mediaTimeMs, ...updates,
        scheduledAtMs: start + mediaTimeMs })
    },
    shopAt(frame, mediaTimeMs, nextMediaTimeMs, options = {}) {
      const { arrival = mediaTimeMs, ...event } = options
      clock = start + arrival
      detector.send({ type: "shopProgress", frame, pts: 90000 + mediaTimeMs, timeBase: [1, 1000],
        mediaTimeMs, detectedAtMs: clock, nextMediaTimeMs, pendingChange: false, ...event })
    },
  }
}

async function finish(session) {
  session.ocr.finish()
  session.detector.finish()
  await session.done
}

function ndjson(...events) {
  return events.map(event => JSON.stringify(event)).join("\n") + "\n"
}

const cardWaitMs = 1000

function subprocessDetail(result) {
  const error = result.error ? `${result.error.code}: ${result.error.message}` : "none"
  return `status=${result.status} signal=${result.signal ?? "none"} error=${error}\n${result.stderr ?? ""}`
}

function assertRendererRan(result) {
  assert.equal(result.error ?? null, null, subprocessDetail(result))
  assert.equal(result.status, 0, subprocessDetail(result))
}

function openDisplay() {
  const child = spawn(process.execPath, [fileURLToPath(displayUrl)])
  const failedToSpawn = new Promise((_, reject) => {
    child.once("error", error => reject(new Error(
      `display failed to start: ${error.code}: ${error.message}`)))
  })
  failedToSpawn.catch(() => {})
  return { child, failedToSpawn, exited: once(child, "exit") }
}

async function raceDisplay(candidates, clear) {
  let waiting = true
  try {
    return await Promise.race(candidates.map(candidate => candidate.then(value => {
      if (!waiting) return undefined
      return value
    }, error => {
      if (!waiting) return undefined
      throw error
    })))
  } finally {
    waiting = false
    clear()
  }
}

async function waitForCard(state, display) {
  let timer
  let timeout
  await raceDisplay([
    new Promise(resolve => {
      timer = setInterval(() => {
        if (state.shownAt !== undefined) resolve()
      }, 5)
    }),
    new Promise((_, reject) => {
      timeout = setTimeout(() => reject(new Error(
        `display produced no card within ${cardWaitMs} ms\n${state.output}`)), cardWaitMs)
    }),
    display.exited.then(() => assert.fail(`display exited before the card\n${state.output}`)),
    display.failedToSpawn,
  ], () => {
    clearInterval(timer)
    clearTimeout(timeout)
  })
}

async function loadReplay() {
  const { replayHud } = await import(replayUrl.href)
  const { createHudRollDecider, replayRealtime } = await import("./realtimeReplay.js")
  const { runtimeObservation } = await import("./runtimeObservation.js")
  const config = JSON.parse(readFileSync(rollConfigUrl, "utf8"))
  const decide = createHudRollDecider(config, { assumeBenchSpace: true, maxAgeMs: 250 })
  return { replayHud, decide, replayRealtime, runtimeObservation }
}

test("refresh cùng PTS không kéo dài hạn gợi ý", { skip, timeout: 3000 }, async t => {
  const { replayHud, decide } = await loadReplay()
  const session = harness(replayHud, decide)
  session.shopAt(0, 0, 100)
  session.ocrAt(0, 0, 4)
  session.ocrAt(0, 0, 40)
  session.shopAt(1, 100, null)
  await finish(session)

  const suggestion = session.rows.find(row => row.type === "suggestion")
  const refresh = session.rows.find(row => row.type === "suggestionRefresh")
  assert.equal(suggestion.at.frame, 0)
  assert.equal(suggestion.at.pts, 90000)
  assert.equal(suggestion.validUntilMediaMs, 250)
  assert.equal(refresh.at.frame, 0)
  assert.equal(refresh.at.pts, 90000)
  assert.equal(refresh.suggestionFrame, suggestion.at.frame)
  assert.equal(refresh.stateRevision, suggestion.stateRevision)
  assert.equal(refresh.validUntilMediaMs, suggestion.validUntilMediaMs)
  assert.ok(refresh.emittedAtMediaMs > suggestion.emittedAtMediaMs)
  assert.equal(session.rows.filter(row => row.type === "suggestion").length, 1)

  // Cùng hạn media, emittedAt muộn hơn. Nếu terminal reset đồng hồ, thẻ sống thêm khoảng 300 ms.
  const card = { type: "suggestion", action: "roll", targetId: "ekko", goldCost: 2,
    at: { frame: 0, pts: 90000 }, stateRevision: suggestion.stateRevision,
    emittedAtMediaMs: 0, validUntilMediaMs: 800 }
  const sameDeadline = { type: "suggestionRefresh", suggestionFrame: 0,
    stateRevision: suggestion.stateRevision, at: { frame: 0, pts: 90000 },
    emittedAtMediaMs: 100, validUntilMediaMs: 800 }
  const display = openDisplay()
  t.after(() => display.child.kill())
  const state = { output: "", shownAt: undefined }
  const expired = new Promise(resolve => display.child.stdout.setEncoding("utf8").on("data", chunk => {
    state.output += chunk
    if (state.shownAt === undefined && state.output.includes("Roll once")) state.shownAt = performance.now()
    if (state.output.includes("state expired")) resolve(performance.now())
  }))
  display.child.stdin.write(ndjson(card))
  await waitForCard(state, display)
  await new Promise(resolve => setTimeout(resolve, 400))
  display.child.stdin.write(ndjson(sameDeadline))
  const expiredAt = await raceDisplay([
    expired,
    display.exited.then(() => assert.fail(`display exited early\n${state.output}`)),
    display.failedToSpawn,
  ], () => {})
  const livedMs = expiredAt - state.shownAt
  assert.ok(livedMs >= 700, `thẻ hết hạn quá sớm (${livedMs} ms)\n${state.output}`)
  assert.ok(livedMs < 980, `refresh cùng hạn đã kéo TTL lên ${livedMs} ms\n${state.output}`)
  assert.equal(state.output.match(/Roll once/g)?.length, 1)
  display.child.stdin.end()
  assert.deepEqual(await display.exited, [0, null])
})

test("OCR đang scout bị loại và mẫu trước lúc mở lại không sống lại", { skip }, async () => {
  const { replayHud, decide } = await loadReplay()
  const session = harness(replayHud, decide, { autoContext: true })
  session.shopAt(0, 0, 17, { context: ownPlanning })
  session.ocrAt(0, 0, 4)
  session.shopAt(1, 17, 51, { context: scouting, arrival: 20 })
  session.ocrAt(1, 17, 28)
  session.shopAt(2, 51, 85, { context: ownPlanning, arrival: 51 })
  session.ocrAt(1, 17, 54)
  session.ocrAt(2, 51, 58)
  session.shopAt(3, 85, null, { context: ownPlanning })
  session.ocrAt(3, 85, 90, { gold: 51 })
  await finish(session)

  const drops = session.rows.filter(row => row.type === "staleOcrDropped")
  assert.deepEqual(drops.map(row => [row.frame, row.reason]), [
    [1, "context_scouting"],
    [1, "before_context_reopened"],
  ])
  const closed = session.rows.find(row => row.type === "invalidate" && row.reason === "context_scouting")
  assert.equal(closed.suggestionFrame, 0)
  assert.equal(Object.hasOwn(closed, "stateRevision"), false)
  const reopen = session.rows.find(row => row.type === "contextObservation" && row.frame === 2 && row.eligible === true)
  const reopenedHud = session.rows.find(row => row.type === "hud" && row.frame === 2)
  assert.ok(session.rows.indexOf(drops[0]) < session.rows.indexOf(reopen))
  assert.ok(session.rows.indexOf(reopen) < session.rows.indexOf(drops[1]))
  assert.ok(session.rows.indexOf(drops[1]) < session.rows.indexOf(reopenedHud))
  assert.equal(reopenedHud.observation.at.frame, 2)
  assert.equal(reopenedHud.observation.at.pts, 90051)
  assert.deepEqual(reopenedHud.observation.context.at, { frame: 2, pts: 90051, timeBase: [1, 1000] })
  assert.equal(reopenedHud.observation.set, 19)
  assert.equal(reopenedHud.observation.patch, "19.1")
  assert.equal(Object.hasOwn(reopenedHud.observation, "action"), false)
  assert.deepEqual(session.rows.filter(row => row.type === "suggestion").map(row => [row.at.frame, row.snapshotId]),
    [[0, "hud-0"], [3, "hud-3"]])
  const revived = session.rows.find(row => row.at?.frame === 3 && row.type === "suggestion")
  assert.equal(revived.at.pts, 90085)
  assert.notEqual(revived.stateRevision, session.rows.find(row => row.type === "suggestion").stateRevision)
})

test("kết thúc luồng sạch loại OCR đang chờ rồi mới thu hồi thẻ cũ", { skip }, async () => {
  const { replayHud, decide } = await loadReplay()
  const session = harness(replayHud, decide)
  session.shopAt(0, 0, null)
  session.ocrAt(0, 0, 4)
  session.ocrAt(1, 40, 8)
  assert.equal(session.rows.at(-1).type, "ocrHeld")
  assert.equal(session.rows.at(-1).reason, "detector_behind")
  await finish(session)

  assert.equal(session.ocr.exitCode, 0)
  assert.equal(session.detector.exitCode, 0)
  assert.deepEqual(session.rows.slice(-2).map(row => [row.type, row.reason, row.frame ?? row.suggestionFrame]), [
    ["staleOcrDropped", "stream_ended", 1],
    ["invalidate", "stream_ended", 0],
  ])
  assert.equal(Object.hasOwn(session.rows.at(-1), "stateRevision"), false)
  const rendered = spawnSync(process.execPath, [fileURLToPath(displayUrl)], {
    input: ndjson(session.rows.find(row => row.type === "suggestion"), session.rows.at(-2), session.rows.at(-1)),
    encoding: "utf8",
  })
  assertRendererRan(rendered)
  assert.match(rendered.stdout, /Roll once/)
  assert.match(rendered.stdout, /No active suggestion · stream ended/)
  assert.equal(rendered.stdout.match(/Roll once/g).length, 1)
})

test("freshness giữ identity snapshot và tách at của ảnh khỏi context", { skip }, async () => {
  const { replayHud, decide, runtimeObservation } = await loadReplay()
  const session = harness(replayHud, decide, { autoContext: true })
  session.shopAt(0, 0, 17, { context: ownPlanning, pendingChange: true })
  session.ocrAt(0, 0, 5, { timeBase: [1, 1000] })
  assert.equal(session.rows.some(row => row.type === "suggestion"), false)
  session.shopAt(1, 17, 80, { context: ownPlanning, arrival: 17 })
  const hudRow = session.rows.find(row => row.type === "hud" && row.frame === 0)
  const suggestion = session.rows.find(row => row.type === "suggestion")
  assert.equal(suggestion.freshnessWaitMs, 12)
  assert.equal(suggestion.snapshotId, "hud-0")
  assert.deepEqual(suggestion.at, { frame: 0, pts: 90000 })
  assert.deepEqual(hudRow.observation.at, { frame: 0, pts: 90000, timeBase: [1, 1000], mediaTimeMs: 0 })
  assert.deepEqual(hudRow.observation.context.at, { frame: 1, pts: 90017, timeBase: [1, 1000] })
  assert.equal(hudRow.observation.set, 19)
  assert.equal(hudRow.observation.patch, "19.1")
  assert.equal(Object.hasOwn(hudRow.observation, "action"), false)
  const identity = structuredClone(hudRow.observation)
  session.ocrAt(0, 0, 30, { timeBase: [1, 1000] })
  session.shopAt(2, 80, null, { context: ownPlanning, arrival: 80 })
  await finish(session)
  assert.deepEqual(hudRow.observation, identity)
  const refresh = session.rows.find(row => row.type === "suggestionRefresh")
  assert.equal(refresh.at.pts, suggestion.at.pts)
  assert.equal(refresh.suggestionFrame, suggestion.at.frame)
  assert.equal(Object.hasOwn(refresh, "snapshotId"), false)
  assert.equal(suggestion.snapshotId, "hud-0")
  assert.equal(refresh.stateRevision, suggestion.stateRevision)
  assert.equal(refresh.validUntilMediaMs, suggestion.validUntilMediaMs)

  const slots = runtimeObservation({
    set: 19, patch: "19.1", hudDetected: true, frame: 0, pts: 90000, mediaTimeMs: 0, timeBase: [1, 1000],
    shopSlots: [{ kind: "empty" }, null, { id: "varus", cost: 1, price: null },
      { id: "ekko", cost: 3, price: 3 }, { id: "ekko", price: 3 }],
  }, { phase: "planning", view: "self", eligible: true, reason: "confirmed", frame: 4, pts: 90068 })
  assert.equal(slots.shop.length, 5)
  assert.deepEqual(slots.at, { frame: 0, pts: 90000, timeBase: [1, 1000], mediaTimeMs: 0 })
  assert.deepEqual(slots.context.at, { frame: 4, pts: 90068, timeBase: null })
  assert.deepEqual(slots.shop[0], { status: "observed", value: { kind: "empty" }, reason: null })
  assert.deepEqual(slots.shop[1], { status: "unknown", value: null, reason: "shop_slot_unreadable" })
  assert.deepEqual(slots.shop[2].value.price, { status: "unknown", value: null, reason: "shop_price_unreadable" })
  assert.deepEqual(slots.shop[4].value.tier, { status: "unknown", value: null, reason: "shop_tier_unreadable" })
  assert.equal(Object.hasOwn(slots, "action"), false)
})

test("replayRealtime giữ nguyên snapshot tổng hợp và từ chối bản trùng", { skip }, async () => {
  const { replayRealtime } = await loadReplay()
  const demo = JSON.parse(readFileSync(demoUrl, "utf8"))
  const input = structuredClone(demo.input)
  const before = structuredClone(input.snapshots)
  const emitted = []
  await replayRealtime(input, demo.config, row => emitted.push(row), { speed: 0 })
  assert.deepEqual(input.snapshots, before)
  const suggestion = emitted.find(row => row.type === "suggestion")
  const source = input.snapshots.find(snapshot => snapshot.id === suggestion.snapshotId)
  assert.ok(source)
  assert.deepEqual(suggestion.at, source.at)
  assert.equal(suggestion.snapshotId, source.id)

  const duplicate = structuredClone(demo.input)
  duplicate.snapshots.push(structuredClone(duplicate.snapshots[0]))
  await assert.rejects(replayRealtime(duplicate, demo.config, () => {}, { speed: 0 }), /duplicate snapshot/)
})
