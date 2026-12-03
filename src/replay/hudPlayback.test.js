import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { EventEmitter } from "node:events"
import { readFileSync } from "node:fs"
import { PassThrough } from "node:stream"
import test from "node:test"
import { replayHud } from "../../scripts/replay-set19-hud.js"
import { createHudRollDecider, createHudXpDecider } from "./realtimeReplay.js"

import { boardEvent } from "./scoutTestSupport.js"

const config = JSON.parse(readFileSync(new URL("../data/fixtures/set19-live-roll/config.json", import.meta.url)))
const xpConfig = JSON.parse(readFileSync(new URL("../data/fixtures/set19-live-xp/hud-config.json", import.meta.url)))
const purchaseConfig = JSON.parse(readFileSync(new URL("../data/fixtures/set19-live-varus/config.json", import.meta.url)))
const hud = {
  set: 19, patch: "19.1", hudDetected: true, gold: 49, hp: 82, level: 8, stage: 4, round: 5,
  xp: { current: 8, needed: 68 }, rerollPrice: 2,
  shopSlots: Array.from({ length: 5 }, (_, i) => ({ id: `champion-${i}`, cost: 3, price: 3 })),
}

function worker(startupMs, records) {
  return spawn(process.execPath, ["--input-type=module", "-e", `
    import { createInterface } from "node:readline";
    import { setTimeout as delay } from "node:timers/promises";
    const [startup, records] = JSON.parse(process.argv[1]);
    const readyAtMs = Date.now() + startup;
    const input = createInterface({ input: process.stdin });
    await delay(startup);
    console.log(JSON.stringify({ type: "ready", firstPts: 90000, timeBase: [1, 1000] }));
    for await (const line of input) {
      const { playbackStartMs } = JSON.parse(line);
      if (playbackStartMs < readyAtMs) throw new Error("shared start precedes worker readiness");
      for (const { arrivesAt, ...record } of records) {
        const deadline = playbackStartMs + arrivesAt;
        while (Date.now() < deadline) await delay(deadline - Date.now());
        console.log(JSON.stringify({
          ...record, scheduledAtMs: playbackStartMs + record.mediaTimeMs, detectedAtMs: Date.now()
        }));
      }
    }
  `, JSON.stringify([startupMs, records])], { stdio: ["pipe", "pipe", "inherit"] })
}

function sample(frame, mediaTimeMs, arrivesAt) {
  return { ...hud, frame, pts: 90000 + mediaTimeMs, mediaTimeMs, arrivesAt }
}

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

function controlledReplay(maxAgeMs = 250, decisionDelayMs = 0, makeDecider = null, autoContext = false,
  sessionTimeoutMs, scoutSettings, emitDelay = () => 0) {
  const ocr = controlledWorker()
  const detector = controlledWorker()
  const rows = []
  let clock = Date.now()
  const now = () => clock
  const decide = makeDecider ? makeDecider(now)
    : createHudRollDecider(config, { assumeBenchSpace: true, maxAgeMs, now })
  const done = replayHud({ ocr, detector, maxAgeMs, now, autoContext, sessionTimeoutMs, scoutSettings,
    decide(hud) {
      clock += decisionDelayMs
      return decide(hud)
    },
    emit(row) {
      rows.push(row)
      clock += emitDelay(row)
    } })
  const ready = { type: "ready", firstPts: 90000, timeBase: [1, 1000] }
  ocr.send(ready)
  detector.send(ready)
  const start = rows[0].playbackStartMs
  return {
    ocr, detector, rows, done,
    moveClockTo(arrival) { clock = start + arrival },
    ocrAt(frame, mediaTimeMs, arrival, updates = {}) {
      clock = start + arrival
      ocr.send({ ...sample(frame, mediaTimeMs), ...updates, scheduledAtMs: start + mediaTimeMs })
    },
    shopAt(frame, mediaTimeMs, nextMediaTimeMs, options = {}) {
      const { arrival = mediaTimeMs, ...event } = options
      clock = start + arrival
      detector.send({ type: "shopProgress", frame, pts: 90000 + mediaTimeMs, timeBase: [1, 1000],
        mediaTimeMs, detectedAtMs: clock, nextMediaTimeMs, pendingChange: false, ...event })
    },
  }
}

const ownPlanning = { phase: "planning", view: "self", eligible: true,
  reason: "confirmed", evidence: ["capacity", "arena", "controls"] }
const scouting = { phase: "planning", view: "scouting", eligible: false,
  reason: "scouting", evidence: ["scouting"] }

test("new game evidence emits advice even if the action is identical; repeated observations only refresh it", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay()
  try {
    shopAt(0, 0, 17)
    ocrAt(0, 0, 4)
    shopAt(1, 17, 34)
    ocrAt(1, 17, 20, { recognitionLatencyMs: 9, shopSlots: hud.shopSlots.map(slot => ({
      price: slot.price, cost: slot.cost, id: slot.id, evidence: "new frame",
    })) })
    shopAt(2, 34, 51)
    ocrAt(2, 34, 39, { hp: 79 })
    shopAt(3, 51, null)
    ocrAt(3, 51, 55, { hp: 79 })
  } finally {
    ocr.finish()
    detector.finish()
    await done
  }
  assert.deepEqual(rows.filter(row => row.type === "suggestion").map(row => [row.at.frame, row.action]),
    [[0, "roll"], [2, "roll"]])
  assert.deepEqual(rows.filter(row => row.type === "suggestionRefresh").map(row => [row.at.frame, row.suggestionFrame]),
    [[1, 0], [3, 2]])
})

test("confirming a new champion's price is new evidence even when the previous champion cost the same", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(250, 0,
    () => ({ frame, pts, mediaTimeMs }) => ({ type: "suggestion", action: "xp", goldCost: 4,
      at: { frame, pts }, mediaTimeMs, validUntilMediaMs: mediaTimeMs + 250 }))
  try {
    shopAt(0, 0, 17)
    ocrAt(0, 0, 4)
    shopAt(1, 17, 34)
    const replacement = { id: "new-champion", cost: 3 }
    ocrAt(1, 17, 20, { shopSlots: [replacement, ...hud.shopSlots.slice(1)] })
    shopAt(2, 34, null)
    ocrAt(2, 34, 38, { shopSlots: [{ ...replacement, price: 3 }, ...hud.shopSlots.slice(1)] })
  } finally {
    ocr.finish()
    detector.finish()
    await done
  }
  assert.ok(rows.some(row => row.type === "suggestion" && row.at.frame === 2))
})

test("temporary loss and recovery of the same HUD data cannot reissue the suggestion", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay()
  try {
    shopAt(0, 0, 17)
    ocrAt(0, 0, 4)
    shopAt(1, 17, 34)
    ocrAt(1, 17, 21, { hp: null })
    shopAt(2, 34, 51)
    ocrAt(2, 34, 38)
    shopAt(3, 51, null)
    ocrAt(3, 51, 55, { gold: 51 })
  } finally {
    ocr.finish()
    detector.finish()
    await done
  }
  assert.deepEqual(rows.filter(row => row.type === "suggestion").map(row => row.at.frame), [0, 3])
  assert.ok(rows.some(row => row.type === "invalidate" && row.reason === "hud_cannot_refresh_state"))
})

test("automatic replay closes on scouting with an unchanged shop and rejects old OCR on reopening", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(250, 0, null, true)
  try {
    shopAt(0, 0, 17)
    ocrAt(0, 0, 4)
    assert.equal(rows.some(row => row.type === "suggestion"), false)
    shopAt(1, 17, 34, { context: ownPlanning })
    ocrAt(1, 17, 23)
    assert.deepEqual(rows.filter(row => row.type === "suggestion").map(row => row.at.frame), [1])

    ocrAt(2, 34, 35)
    assert.equal(rows.at(-1).reason, "detector_behind")
    shopAt(2, 34, 51, { context: scouting, arrival: 36 })
    assert.equal(rows.find(row => row.type === "invalidate").reason, "context_scouting")
    assert.equal(rows.find(row => row.type === "invalidate").imageAt.pts, 90034)
    shopAt(3, 51, 68, { context: ownPlanning })
    ocrAt(2, 34, 54)
    ocrAt(3, 51, 55)
    assert.deepEqual(rows.filter(row => row.type === "suggestion").map(row => row.at.frame), [1])
    assert.ok(rows.some(row => row.reason === "before_context_reopened"))
    shopAt(4, 68, 85, { context: ownPlanning })
    ocrAt(4, 68, 71, { gold: 51 })
    assert.equal(rows.at(-1).type, "suggestion")
    shopAt(5, 85, null)
    assert.ok(rows.some(row => row.type === "invalidate" && row.reason === "context_missing"))
  } finally {
    ocr.finish()
    detector.finish()
    await done
  }
})

test("automatic context expires while the detector is silent even with a fresh OCR state", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] })
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(250, 0, null, true)
  try {
    shopAt(0, 0, 17, { context: ownPlanning })
    ocrAt(0, 0, 4)
    assert.ok(rows.some(row => row.type === "suggestion"))
    t.mock.timers.tick(34)
    assert.equal(rows.find(row => row.type === "invalidate")?.reason, "context_detector_timeout")
    shopAt(1, 17, 51, { context: ownPlanning, arrival: 36 })
    ocrAt(0, 0, 38)
    assert.equal(rows.at(-1).reason, "before_context_reopened")
    ocrAt(1, 17, 40)
    assert.equal(rows.at(-1).type, "hud")
    shopAt(2, 51, null, { context: ownPlanning })
    ocrAt(2, 51, 55, { gold: 51 })
    assert.equal(rows.at(-1).type, "suggestion")
  } finally {
    ocr.finish()
    detector.finish()
    await done
  }
})

test("a finite capture session fails when both logical streams stall", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] })
  const { done, ocr, detector } = controlledReplay(250, 0, null, true, 2000)
  t.mock.timers.tick(2000)
  // Finish both even on the old implementation so the test can prove the missing deadline.
  await Promise.resolve()
  await Promise.resolve()
  try {
    assert.equal(ocr.exitCode, 1)
    assert.equal(detector.exitCode, 1)
  } finally {
    if (ocr.exitCode === null) ocr.finish(0)
    if (detector.exitCode === null) detector.finish(0)
    await assert.rejects(done, /capture session exceeded its deadline/)
  }
})

test("automatic replay withdraws an active suggestion when the detector fails", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(250, 0, null, true)
  shopAt(0, 0, 17, { context: ownPlanning })
  ocrAt(0, 0, 4)
  detector.finish(1)
  await assert.rejects(done, /shop detector ended/)
  assert.ok(rows.some(row => row.type === "suggestion"))
  assert.ok(rows.some(row => row.type === "invalidate" && row.reason === "stream_ended"))
  assert.equal(ocr.exitCode, 1)
})

test("XP changes withdraw the suggestion and delayed older OCR cannot restore it", async () => {
  const replay = controlledReplay(250, 0,
    now => createHudXpDecider(xpConfig, { maxAgeMs: 250, now }))
  const originalNow = replay.ocrAt
  replay.shopAt(0, 0, 17)
  originalNow(0, 0, 4, { level: 7, stage: 4, gold: 28, xp: { current: 56, needed: 60 } })
  assert.equal(replay.rows.find(row => row.type === "suggestion")?.action, "xp", JSON.stringify(replay.rows))
  replay.shopAt(1, 17, 34)
  originalNow(1, 17, 22, { hudDetected: false, xp: null })
  replay.shopAt(2, 34, 51)
  originalNow(2, 34, 38, { level: 8, stage: 4, gold: 24, xp: { current: 0, needed: 68 } })
  originalNow(0, 0, 52, { level: 7, stage: 4, gold: 28, xp: { current: 56, needed: 60 } })
  replay.shopAt(3, 51, null)
  replay.ocr.finish()
  replay.detector.finish()
  await replay.done
  assert.equal(replay.rows.find(row => row.type === "invalidate")?.reason, "hud_cannot_refresh_state")
  assert.ok(replay.rows.some(row => row.type === "abstain" && row.reason === "hud_unobserved"))
  assert.deepEqual(replay.rows.filter(row => row.type === "suggestion").map(row => row.at.frame), [0])
  assert.equal(replay.rows.find(row => row.type === "staleOcrDropped")?.reason, "older_hud_after_newer_state")
})

test("a visual economy change blocks old XP OCR even when the shop stays the same", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(250, 0,
    now => createHudXpDecider(xpConfig, { maxAgeMs: 250, now }))
  const economy = { level: 7, stage: 4, gold: 48, xp: { current: 48, needed: 60 } }
  try {
    shopAt(0, 0, 17)
    ocrAt(0, 0, 4, economy)
    shopAt(1, 17, 34)
    ocrAt(1, 17, 35, economy)
    shopAt(2, 34, 51, { economyChanged: true, arrival: 36 })
    ocrAt(2, 34, 40, { ...economy, gold: 44, xp: { current: 52, needed: 60 } })
    shopAt(3, 51, null)
  } finally {
    ocr.finish()
    detector.finish()
    await done
  }
  assert.deepEqual(rows.filter(row => row.type === "suggestion").map(row => row.at.frame), [0, 2])
  assert.equal(rows.find(row => row.type === "invalidate")?.reason, "economy_changed")
  assert.equal(rows.find(row => row.type === "staleOcrDropped")?.reason, "economy_changed")
  assert.ok(rows.filter(row => row.type === "suggestion").every(row => row.shopVersion === 0))
})

test("a visual loss of the bench vacancy blocks old purchase OCR across reopening", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(250, 0,
    now => createHudRollDecider(purchaseConfig, { maxAgeMs: 250, now }))
  const purchase = { level: 3, stage: 1, round: 4, gold: 2, benchFreeSlot: 4,
    shopSlots: [{ id: "varus", cost: 1, price: 1 }, ...hud.shopSlots.slice(1)] }
  try {
    shopAt(0, 0, 17, { benchFreeSlot: 4 })
    ocrAt(0, 0, 4, purchase)
    shopAt(1, 17, 34, { benchFreeSlot: 4 })
    ocrAt(1, 17, 35, purchase)
    shopAt(2, 34, 51, { benchFreeSlot: null, arrival: 36 })
    ocrAt(2, 34, 40, purchase)
    shopAt(3, 51, 68, { benchFreeSlot: 4 })
    ocrAt(2, 34, 55, purchase)
    ocrAt(3, 51, 57, purchase)
    shopAt(4, 68, null, { benchFreeSlot: 4 })
  } finally {
    ocr.finish()
    detector.finish()
    await done
  }
  assert.deepEqual(rows.filter(row => row.type === "suggestion").map(row => row.at.frame), [0])
  assert.ok(rows.some(row => row.type === "hud" && row.frame === 3))
  assert.equal(rows.find(row => row.type === "invalidate")?.reason, "bench_vacancy_lost")
  assert.ok(rows.some(row => row.type === "abstain" && row.reason === "bench_vacancy_unobserved"))
  assert.deepEqual(rows.filter(row => row.type === "staleOcrDropped").map(row => row.reason),
    ["bench_visibility_changed", "bench_visibility_changed"])
})

test("old OCR arriving after the change frame waits even before the detector reports suspicion", async () => {
  const replay = controlledReplay()
  try {
    replay.ocrAt(0, 0, 18)
    assert.equal(replay.rows.filter(row => row.type === "suggestion").length, 0)
    replay.shopAt(0, 0, 17, { arrival: 18 })
    replay.shopAt(1, 17, 34, { pendingChange: true, arrival: 19 })
    replay.shopAt(2, 34, null, { type: "shopChange", shopVersion: 1, slot: 1 })
  } finally {
    replay.ocr.finish()
    replay.detector.finish()
    await replay.done
  }
  assert.equal(replay.rows.filter(row => row.type === "suggestion").length, 0)
  const dropped = replay.rows.find(row => row.type === "staleOcrDropped")
  assert.equal(dropped.reason, "shop_version_changed")
  assert.equal(dropped.currentShopVersion, 1)
})

test("stable shop releases OCR as soon as the detector catches up and clears a candidate", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay()
  shopAt(0, 0, 17)
  ocrAt(0, 0, 6)
  shopAt(1, 17, 34, { pendingChange: true })
  ocrAt(1, 17, 22)
  assert.deepEqual(rows.filter(row => row.type === "suggestion").map(row => row.at.frame), [0])
  shopAt(2, 34, 50)
  const decisions = rows.filter(row => ["suggestion", "suggestionRefresh"].includes(row.type))
  assert.deepEqual(decisions.map(row => [row.at.frame, row.type, row.freshnessWaitMs]),
    [[0, "suggestion", 0], [1, "suggestionRefresh", 12]])
  shopAt(3, 50, null)
  ocr.finish()
  detector.finish()
  await done
})

test("the previous frame cannot authorize OCR when the next detector record is late", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay()
  shopAt(0, 0, 17)
  ocrAt(0, 0, 18)
  assert.equal(rows.at(-1).reason, "detector_behind")
  shopAt(1, 17, 34, { pendingChange: true, arrival: 21 })
  assert.equal(rows.some(row => row.type === "suggestion"), false)
  shopAt(2, 34, null, { type: "shopChange", shopVersion: 1, slot: 1 })
  ocr.finish()
  detector.finish()
  await done
  assert.equal(rows.at(-1).reason, "shop_version_changed")
})

test("a decision that crosses the next frame deadline waits before publishing", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(250, 2)
  shopAt(0, 0, 17)
  ocrAt(0, 0, 15)
  assert.equal(rows.at(-1).type, "ocrHeld")
  shopAt(1, 17, 34, { pendingChange: true })
  shopAt(2, 34, null, { type: "shopChange", shopVersion: 1, slot: 1 })
  ocr.finish()
  detector.finish()
  await done
  assert.equal(rows.some(row => row.type === "suggestion"), false)
  assert.equal(rows.at(-1).reason, "shop_version_changed")
})

test("covering drops every queued OCR sample and the unchanged shop stays silent", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay()
  shopAt(0, 0, 17)
  ocrAt(0, 0, 4)
  shopAt(1, 17, 34, { pendingChange: true })
  ocrAt(1, 17, 22)
  ocrAt(2, 34, 35)
  shopAt(2, 34, 50, { type: "shopCovered", reason: "shop_panel_occluded", arrival: 36 })
  shopAt(3, 50, 67, { type: "shopVisible" })
  ocrAt(2, 34, 51)
  ocrAt(3, 50, 52)
  shopAt(4, 67, null)
  ocr.finish()
  detector.finish()
  await done
  assert.deepEqual(rows.filter(row => row.type === "staleOcrDropped").map(row => row.reason),
    ["shop_covered", "shop_covered", "before_shop_reopened"])
  assert.deepEqual(rows.filter(row => row.type === "suggestion").map(row => [row.at.frame, row.shopVersion]),
    [[0, 0]])
  assert.ok(rows.some(row => row.type === "hud" && row.frame === 3))
  assert.equal(rows.find(row => row.type === "invalidate").reason, "shop_covered")
})

test("queued samples age out and the stream discards any remaining sample on a clean end", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(40)
  shopAt(0, 0, 17)
  ocrAt(0, 0, 4)
  shopAt(1, 17, 34, { pendingChange: true })
  ocrAt(1, 17, 20)
  shopAt(2, 34, 67, { pendingChange: true })
  ocrAt(2, 34, 47)
  shopAt(3, 67, null, { pendingChange: true })
  ocr.finish()
  detector.finish()
  await done
  assert.deepEqual(rows.filter(row => row.type === "staleOcrDropped").map(row => [row.frame, row.reason]),
    [[1, "state_expired_before_emit"], [2, "stream_ended"]])
  assert.equal(rows.at(-1).reason, "stream_ended")
})

test("a failed worker ends replay, drops queued OCR and withdraws the active suggestion", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay()
  shopAt(0, 0, 17)
  ocrAt(0, 0, 4)
  ocrAt(1, 17, 18)
  detector.finish(2)
  ocrAt(2, 34, 35)
  await assert.rejects(done, /shop detector ended with 2/)
  assert.equal(ocr.exitCode, 1)
  assert.equal(rows.some(row => row.frame === 2 || row.at?.frame === 2), false)
  assert.deepEqual(rows.slice(-2).map(row => [row.type, row.reason]),
    [["staleOcrDropped", "stream_ended"], ["invalidate", "stream_ended"]])
})

test("a worker that stops reporting after its peer exits cannot keep replay open", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(15)
  shopAt(0, 0, 17)
  ocrAt(0, 0, 3)
  ocr.finish()
  await assert.rejects(done, /shop detector stalled after its peer ended/)
  assert.equal(detector.exitCode, 1)
  assert.equal(rows.at(-1).type, "invalidate")
})

const change = {
  type: "shopChange", pts: 90150, frame: 9, mediaTimeMs: 150,
  arrivesAt: 150, shopVersion: 1, slot: 3, timeBase: [1, 1000],
}

async function replay(startupMs, samples, detectorEvents = [change]) {
  const emitted = []
  const maxAgeMs = 1000
  const explicitEvents = new Map(detectorEvents.map(row => [row.mediaTimeMs, row]))
  const offsets = [...new Set([0, ...explicitEvents.keys(), ...samples.map(row => row.mediaTimeMs)])].sort((a, b) => a - b)
  const records = offsets.map((offset, i) => ({
    type: "shopProgress", frame: i, mediaTimeMs: offset, pts: 90000 + offset, arrivesAt: offset,
    timeBase: [1, 1000], ...explicitEvents.get(offset),
    pendingChange: false, nextMediaTimeMs: offsets[i + 1] ?? null,
  }))
  await replayHud({
    ocr: worker(startupMs, samples),
    detector: worker(0, records),
    decide: createHudRollDecider(config, { assumeBenchSpace: true, maxAgeMs }),
    maxAgeMs,
    emit: record => emitted.push(record),
  })
  return emitted
}

test("both workers start on one clock even when OCR initialization is slower than the change offset", {
  timeout: 5000,
}, async () => {
  const rows = await replay(300, [sample(0, 0, 0)])
  const start = rows[0]
  const event = rows.find(row => row.type === "shopChange")
  assert.equal(start.type, "playbackStart")
  assert.equal(start.firstPts, 90000)
  assert.equal(event.pts, 90150)
  assert.ok(event.detectedAtMs >= start.playbackStartMs + event.mediaTimeMs)
  assert.ok(event.emittedAtMediaMs >= 150)
  assert.equal(rows.find(row => row.type === "hud").scheduledAtMs, start.playbackStartMs)
})

test("delayed pre-change OCR cannot republish a withdrawn suggestion", { timeout: 5000 }, async () => {
  const rows = await replay(0, [sample(0, 0, 0), sample(6, 100, 260), sample(18, 300, 320)])
  const relevant = rows.filter(row => ["suggestion", "invalidate", "shopChange", "staleOcrDropped"].includes(row.type))
  assert.deepEqual(relevant.map(row => row.type), [
    "suggestion", "invalidate", "shopChange", "staleOcrDropped", "suggestion", "invalidate",
  ])
  const [first, withdrawal, , dropped, next] = relevant
  assert.equal(first.at.frame, 0)
  assert.equal(withdrawal.reason, "shop_changed")
  assert.equal(withdrawal.suggestionFrame, 0)
  assert.deepEqual(withdrawal.imageAt, { frame: 9, pts: 90150, timeBase: [1, 1000], mediaTimeMs: 150 })
  assert.ok(withdrawal.emittedAtMediaMs >= 150)
  assert.equal(dropped.pts, 90100)
  assert.equal(dropped.capturedShopVersion, 0)
  assert.equal(dropped.currentShopVersion, 1)
  assert.equal(next.at.frame, 18)
  assert.equal(next.shopVersion, 1)
})

const cover = {
  type: "shopCovered", reason: "shop_panel_occluded", pts: 90150, frame: 9,
  mediaTimeMs: 150, arrivesAt: 150, timeBase: [1, 1000],
}
const reveal = {
  type: "shopVisible", pts: 90300, frame: 18, mediaTimeMs: 300,
  arrivesAt: 300, timeBase: [1, 1000],
}

test("covering the same shop withdraws the suggestion without reissuing it on reopen", {
  timeout: 5000,
}, async () => {
  const samples = [sample(0, 0, 0), sample(4, 80, 210), sample(7, 120, 360),
    sample(13, 220, 380), sample(20, 340, 430)]
  const rows = await replay(0, samples, [cover, reveal])
  assert.equal(rows.filter(row => row.type === "shopChange").length, 0)
  const withdrawal = rows.find(row => row.reason === "shop_covered" && row.type === "invalidate")
  assert.equal(withdrawal.suggestionFrame, 0)
  assert.equal(withdrawal.at.pts, 90150)
  assert.equal(withdrawal.occlusionReason, "shop_panel_occluded")
  assert.equal(rows.find(row => row.type === "shopCovered").shopVersion, 0)
  assert.equal(rows.find(row => row.type === "shopVisible").shopVersion, 0)
  assert.deepEqual(rows.filter(row => row.type === "staleOcrDropped").map(row => [row.frame, row.reason]), [
    [4, "shop_covered"], [7, "before_shop_reopened"], [13, "before_shop_reopened"],
  ])
  assert.deepEqual(rows.filter(row => row.type === "suggestion").map(row => [row.at.frame, row.shopVersion]),
    [[0, 0]])
  assert.ok(rows.some(row => row.type === "hud" && row.frame === 20))
})

test("a different shop changes version once before replay resumes", { timeout: 5000 }, async () => {
  const changedOnReveal = { ...reveal, type: "shopChange", shopVersion: 1, slot: 3, reopened: true }
  const rows = await replay(0, [sample(0, 0, 0), sample(7, 120, 360), sample(20, 340, 430)],
    [cover, changedOnReveal])
  const changes = rows.filter(row => row.type === "shopChange")
  assert.deepEqual(changes.map(row => [row.pts, row.shopVersion]), [[90300, 1]])
  const opened = rows.find(row => row.type === "shopVisible")
  assert.equal(opened.shopVersion, 1)
  assert.ok(rows.indexOf(opened) > rows.indexOf(changes[0]))
  assert.equal(rows.find(row => row.type === "staleOcrDropped").frame, 7)
  assert.deepEqual(rows.filter(row => row.type === "suggestion").map(row => [row.at.frame, row.shopVersion]),
    [[0, 0], [20, 1]])
})

test("OCR-only replay runs without a detector or a shared clock handshake", { timeout: 5000 }, async () => {
  const ocr = spawn(process.execPath, ["--input-type=module", "-e", `
    const sample = JSON.parse(process.argv[1]);
    console.log(JSON.stringify({ ...sample, scheduledAtMs: Date.now() }));
  `, JSON.stringify(sample(0, 0, 0))], { stdio: ["ignore", "pipe", "inherit"] })
  const emitted = []
  const maxAgeMs = 1000
  await replayHud({
    ocr,
    decide: createHudRollDecider(config, { assumeBenchSpace: true, maxAgeMs }),
    maxAgeMs,
    emit: row => emitted.push(row),
  })
  assert.deepEqual(emitted.map(row => row.type), ["hud", "suggestion", "invalidate"])
  assert.equal(emitted[1].action, "roll")
  assert.equal(emitted[2].reason, "stream_ended")
  assert.ok(emitted.every(row => !Object.hasOwn(row, "shopVersion")))
  assert.equal(Object.hasOwn(emitted[0], "capturedShopVersion"), false)
})

test("scout collects while the advice guard is closed and increments only a confirmed move", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(250, 0, null, true, undefined, {})
  const read = (time, next, owner, units) => shopAt(time, time, next, {
    context: scouting, boardObservation: boardEvent(time, owner, units).boardObservation,
  })
  try {
    read(0, 20, "a", [["varus", 0, 1]])
    ocrAt(0, 0, 4)
    read(20, 40, "a", [["varus", 0, 1]])
    read(40, 60, "a", [["varus", 0, 5]])
    ocrAt(40, 40, 45)
    read(60, 80, "a", [["varus", 0, 5]])
    shopAt(80, 80, null, { context: ownPlanning })
  } finally {
    ocr.finish()
    detector.finish()
    await done
  }
  assert.equal(rows.filter(row => row.type === "suggestion").length, 0)
  assert.deepEqual(rows.filter(row => row.type === "scoutMove").map(row => [row.pts, row.stateRevision]), [[90040, 1]])
})

const positioningConfig = { unitId: "galio", opponentUnitId: "varus" }
const quietDecider = () => hud => ({ type: "abstain", at: { frame: hud.frame, pts: hud.pts }, mediaTimeMs: hud.mediaTimeMs })
function boardStep(replay, time, next, owner, units, options = {}) {
  const event = boardEvent(time, owner, units, options)
  const context = options.blocked ? { ...ownPlanning, phase: "combat", eligible: false, reason: "combat" }
    : options.self ? ownPlanning : scouting
  const timing = options.preparedAt === undefined ? {} : {
    arrival: options.preparedAt,
    frameReadAtMs: replay.rows[0].playbackStartMs + options.preparedAt - 2,
    framePreparedAtMs: replay.rows[0].playbackStartMs + options.preparedAt - 1,
  }
  replay.shopAt(time, time, next, { ...timing, context, boardObservation: event.boardObservation })
}

test("prepared detector frames bridge a worker stall without applying future evidence or repeating the move", async () => {
  const replay = controlledReplay(250, 0, quietDecider, true, undefined, positioningConfig)
  const original = [["varus", 0, 1]]
  const moved = [["varus", 0, 5]]
  const home = [["galio", 3, 4]]
  const suggestions = () => replay.rows.filter(row => row.type === "suggestion")
  try {
    boardStep(replay, 0, 20, "a", original)
    boardStep(replay, 20, 40, "a", moved)
    boardStep(replay, 40, 60, "a", moved, { preparedAt: 24 })
    boardStep(replay, 60, 80, "self", home, { self: true, preparedAt: 25 })
    boardStep(replay, 80, 100, "self", home, { self: true, preparedAt: 26 })
    boardStep(replay, 100, 120, "self", home, { self: true, blocked: true, preparedAt: 27 })
    replay.ocrAt(40, 40, 49, { round: 3 })
    assert.equal(suggestions().length, 0)
    replay.ocrAt(60, 60, 79, { round: 3 })
    assert.equal(suggestions().length, 0)
    replay.ocrAt(60, 60, 84, { round: 3 })
    assert.deepEqual(suggestions().map(row => [row.action, row.at.pts, row.scoutEvidence.afterAt.pts]),
      [["position", 90080, 90020]])
    const applied = suggestions()[0].contextAt
    assert.ok(applied.framePreparedAtMs < applied.detectedAtMs)
    assert.ok(applied.detectedAtMs >= replay.rows[0].playbackStartMs + applied.mediaTimeMs)
    replay.ocrAt(80, 80, 95, { round: 3 })
    replay.ocrAt(80, 80, 101, { round: 3 })
    assert.ok(replay.rows.some(row => row.type === "invalidate" && row.reason === "context_combat"))
    boardStep(replay, 120, null, "self", home, { self: true })
    replay.ocrAt(120, 120, 125, { round: 3 })
  } finally {
    replay.ocr.finish()
    replay.detector.finish()
    await replay.done
  }
  assert.equal(suggestions().length, 1)
})

test("buffered context cannot revive an OCR sample at the exact age limit", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] })
  const replay = controlledReplay(50, 0, quietDecider, true, undefined, positioningConfig)
  try {
    boardStep(replay, 0, 20, "a", [["varus", 0, 1]])
    boardStep(replay, 20, 40, "a", [["varus", 0, 5]])
    const home = [["galio", 3, 4]]
    for (const [frame, next] of [[40, 55], [55, 70], [70, 90], [90, 110], [110, null]]) {
      boardStep(replay, frame, next, "self", home, { self: true, preparedAt: 30 })
    }
    // The detector has returned, but the playback event loop does not run until PTS 90.
    replay.ocrAt(40, 40, 90, { round: 3 })
    assert.equal(replay.rows.at(-1).reason, "state_expired_before_emit")
    assert.equal(replay.rows.filter(row => row.type === "suggestion").length, 0)
    replay.detector.finish()
    replay.moveClockTo(110)
    t.mock.timers.tick(20)
    assert.equal(replay.rows.filter(row => row.type === "contextObservation").at(-1).pts, 90110)
    replay.ocrAt(110, 110, 111, { round: 3 })
  } finally {
    replay.ocr.finish()
    if (replay.detector.exitCode === null) replay.detector.finish()
    await replay.done
  }
  assert.equal(replay.rows.filter(row => row.type === "suggestion").length, 1)
})

test("detector timeout and reopening do not reissue an already suggested scout move", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] })
  const replay = controlledReplay(250, 0, quietDecider, true, undefined, positioningConfig)
  const home = [["galio", 3, 4]]
  try {
    boardStep(replay, 0, 20, "a", [["varus", 0, 1]])
    boardStep(replay, 20, 40, "a", [["varus", 0, 5]])
    boardStep(replay, 40, 60, "self", home, { self: true })
    replay.ocrAt(40, 40, 45, { round: 3 })
    replay.moveClockTo(79)
    t.mock.timers.tick(39)
    assert.equal(replay.rows.some(row => row.type === "contextTimeout"), false)
    replay.moveClockTo(80)
    t.mock.timers.tick(1)
    assert.equal(replay.rows.find(row => row.type === "contextTimeout").deadlineMediaMs, 80)
    assert.equal(replay.rows.find(row => row.type === "invalidate").reason, "context_detector_timeout")
    boardStep(replay, 60, 100, "self", home, { self: true, preparedAt: 81 })
    replay.ocrAt(60, 60, 84, { round: 3 })
    replay.ocrAt(60, 60, 85, { round: 3 })
    boardStep(replay, 100, null, "self", home, { self: true })
  } finally {
    replay.ocr.finish()
    replay.detector.finish()
    await replay.done
  }
  assert.equal(replay.rows.filter(row => row.type === "suggestion").length, 1)
})

test("slow HUD logging cannot publish a move after a buffered combat frame is due", async () => {
  const replay = controlledReplay(250, 0, quietDecider, true, undefined, positioningConfig,
    row => row.type === "hud" ? 6 : 0)
  const home = [["galio", 3, 4]]
  try {
    boardStep(replay, 0, 20, "a", [["varus", 0, 1]])
    boardStep(replay, 20, 40, "a", [["varus", 0, 5]])
    boardStep(replay, 40, 60, "self", home, { self: true })
    boardStep(replay, 60, 80, "self", home, { self: true, blocked: true, preparedAt: 45 })
    replay.ocrAt(40, 40, 56, { round: 3 })
    boardStep(replay, 80, null, "self", home, { self: true })
  } finally {
    replay.ocr.finish()
    replay.detector.finish()
    await replay.done
  }
  assert.equal(replay.rows.filter(row => row.type === "suggestion").length, 0)
  assert.equal(replay.rows.filter(row => row.type === "hud").length, 1)
  assert.ok(replay.rows.some(row => row.type === "ocrDecisionDropped" && row.reason === "context_combat"))
})

test("offers one conditional adjacent front-row move after returning with fresh evidence", async () => {
  const replay = controlledReplay(250, 0, quietDecider, true, undefined, positioningConfig)
  try {
    boardStep(replay, 0, 20, "a", [["varus", 0, 1]])
    boardStep(replay, 20, 40, "self", [["galio", 3, 4]], { self: true })
    boardStep(replay, 40, 60, "a", [["varus", 0, 5]])
    replay.ocrAt(40, 40, 43, { round: 3 })
    boardStep(replay, 60, 80, "self", [["galio", 3, 4]], { self: true })
    replay.ocrAt(40, 40, 62, { round: 3 })
    replay.ocrAt(60, 60, 65, { round: 3 })
    boardStep(replay, 80, 100, "a", [["varus", 0, 5]])
    boardStep(replay, 100, 120, "self", [["galio", 3, 4]], { self: true })
    replay.ocrAt(100, 100, 105, { round: 3, gold: 51 })
    boardStep(replay, 120, null, "self", [["galio", 3, 4]], { self: true, blocked: true })
    replay.ocrAt(120, 120, 124, { round: 3 })
  } finally {
    replay.ocr.finish()
    replay.detector.finish()
    await replay.done
  }
  const [suggestion, ...extra] = replay.rows.filter(row => row.type === "suggestion")
  assert.deepEqual(extra, [])
  assert.deepEqual([suggestion.action, suggestion.at.pts, suggestion.unitId, suggestion.from.col,
    suggestion.to.col, suggestion.opponentId, suggestion.condition], ["position", 90060, "galio", 4, 3, "a", "if_facing_scouted_opponent"])
  assert.equal(suggestion.scoutEvidence.afterAt.pts, 90040)
  assert.ok(replay.rows.some(row => row.reason === "before_context_reopened"))
})

test("positioning abstains for superseded, expired, occupied, and missing self evidence", async () => {
  for (const [expected, opts, self] of [
    ["scout_move_missing", { opponent: true }, [["galio", 3, 4]]],
    ["scout_move_expired", { maxScoutAgeMs: 30 }, [["galio", 3, 4]]],
    ["destination_unconfirmed_empty", {}, [["galio", 3, 4], ["neeko", 3, 3]]],
    ["self_unit_unconfirmed", {}, [["neeko", 3, 4]]],
    ["destination_unconfirmed_empty", { partial: true }, [["galio", 3, 4]]],
  ]) {
    const replay = controlledReplay(250, 0, quietDecider, true, undefined, { ...positioningConfig, ...opts })
    try {
      boardStep(replay, 0, 20, "a", [["varus", 0, 1]])
      boardStep(replay, 20, 40, "a", [["varus", 0, 5]])
      if (opts.opponent) boardStep(replay, 40, 60, "b", [["varus", 0, 1]])
      else boardStep(replay, 40, 60, "self", self, { self: true, partial: opts.partial })
      boardStep(replay, 60, null, "self", self, { self: true, partial: opts.partial })
      replay.ocrAt(60, 60, 65, { round: 3 })
    } finally {
      replay.ocr.finish()
      replay.detector.finish()
      await replay.done
    }
    assert.equal(replay.rows.filter(row => row.type === "suggestion").length, 0)
    assert.ok(replay.rows.some(row => row.type === "positioningCheck" && row.reason === expected), expected)
  }
})

test("newly confirmed self tile can offer positioning after economy used the scout revision", async () => {
  const replay = controlledReplay(250, 0, null, true, undefined, positioningConfig)
  try {
    boardStep(replay, 0, 20, "a", [["varus", 0, 1]])
    boardStep(replay, 20, 40, "a", [["varus", 0, 5]])
    boardStep(replay, 40, 60, "self", [["galio", 3, 4]], { self: true, partial: true })
    replay.ocrAt(40, 40, 45, { round: 3 })
    boardStep(replay, 60, 80, "self", [["galio", 3, 4]], { self: true })
    replay.ocrAt(60, 60, 65, { round: 3 })
    boardStep(replay, 80, null, "self", [["galio", 3, 4]], { self: true })
    replay.ocrAt(80, 80, 85, { round: 3 })
  } finally {
    replay.ocr.finish()
    replay.detector.finish()
    await replay.done
  }
  const suggestions = replay.rows.filter(row => row.type === "suggestion")
  assert.deepEqual(suggestions.map(row => row.action), ["roll", "position"])
  assert.equal(suggestions[1].stateRevision, suggestions[0].stateRevision + 1)
})

test("scout mode does not reissue a roll from a camera-only shop version change", async () => {
  const replay = controlledReplay(250, 0, null, true, undefined, positioningConfig)
  try {
    boardStep(replay, 0, 20, "self", [["galio", 3, 4]], { self: true })
    replay.ocrAt(0, 0, 4, { round: 3 })
    replay.shopAt(20, 20, 40, { context: scouting, type: "shopChange", shopVersion: 1 })
    boardStep(replay, 40, 60, "self", [["galio", 3, 4]], { self: true })
    replay.ocrAt(40, 40, 45, { round: 3 })
    boardStep(replay, 60, null, "self", [["galio", 3, 4]], { self: true })
    replay.ocrAt(60, 60, 65, { round: 3, gold: 51 })
  } finally {
    replay.ocr.finish()
    replay.detector.finish()
    await replay.done
  }
  assert.deepEqual(replay.rows.filter(row => row.type === "suggestion").map(row => row.at.frame), [0, 60])
})

test("replay and screen samples publish the same observation contract and keep empty separate from unknown", async () => {
  for (const source of ["replay", "screen"]) {
    const { rows, done, detector, ocr, shopAt, ocrAt } = controlledReplay(250, 2, null, true)
    try {
      shopAt(0, 0, null, { context: ownPlanning })
      ocrAt(0, 0, 4, { shopSlots: [{ kind: "empty" }, null, { id: "varus", cost: 1, price: null }],
        timeBase: [1, 1000], ...(source === "screen" && { captureStartedAtMs: 1000, capturedAtMs: 1010 }) })
    } finally {
      ocr.finish()
      detector.finish()
      await done
    }
    const { observation, decisionDurationMs } = rows.find(row => row.type === "hud")
    assert.equal(decisionDurationMs, 2)
    assert.equal(observation.schemaVersion, "tft.runtime.observation.v1")
    assert.equal(observation.source, source)
    assert.deepEqual(observation.at, { frame: 0, pts: 90000, timeBase: [1, 1000], mediaTimeMs: 0,
      ...(source === "screen" && { captureStartedAtMs: 1000, capturedAtMs: 1010 }) })
    assert.equal(observation.context.phase, "planning")
    assert.equal(observation.shop.length, 5)
    assert.deepEqual(observation.shop[0], { status: "observed", value: { kind: "empty" }, reason: null })
    assert.deepEqual(observation.shop[1], { status: "unknown", value: null, reason: "shop_slot_unreadable" })
    assert.deepEqual(observation.shop[2].value.price, { status: "unknown", value: null, reason: "shop_price_unreadable" })
    assert.equal(observation.shop[2].value.tier.value, 1)
    assert.equal(Object.hasOwn(observation, "action"), false)
  }
})

test("a repeated live read followed by a shop change withdraws before one new suggestion", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(250, 0, null, true)
  try {
    shopAt(0, 0, 17, { context: ownPlanning })
    ocrAt(0, 0, 4)
    shopAt(1, 17, 34, { context: ownPlanning })
    ocrAt(1, 17, 21)
    shopAt(2, 34, 51, { context: ownPlanning, pendingChange: true })
    ocrAt(2, 34, 39)
    shopAt(3, 51, 68, { context: ownPlanning, type: "shopChange", shopVersion: 1, slot: 1 })
    ocrAt(3, 51, 55, { shopSlots: [{ id: "replacement", cost: 2, price: 2 }, ...hud.shopSlots.slice(1)] })
    shopAt(4, 68, null, { context: ownPlanning })
    ocrAt(4, 68, 72, { shopSlots: [{ id: "replacement", cost: 2, price: 2 }, ...hud.shopSlots.slice(1)] })
  } finally {
    ocr.finish()
    detector.finish()
    await done
  }
  const events = rows.flatMap(row => {
    if (row.type === "invalidate" && row.reason === "shop_changed") return [[row.type, row.suggestionFrame]]
    if (row.type === "staleOcrDropped") return [[row.reason, row.frame]]
    if (["suggestion", "suggestionRefresh"].includes(row.type)) return [[row.type, row.at.frame]]
    return []
  })
  assert.deepEqual(events, [["suggestion", 0], ["suggestionRefresh", 1],
    ["invalidate", 0], ["shop_version_changed", 2], ["suggestion", 3], ["suggestionRefresh", 4]])
})

test("primary screen capture is a distinct CLI source", async () => {
  const run = args => new Promise((resolve, reject) => {
    const child = spawn(process.execPath, ["scripts/replay-set19-hud.js", ...args])
    let stderr = ""
    child.stderr.on("data", chunk => { stderr += chunk })
    child.on("error", reject)
    child.on("close", code => resolve({ code, stderr }))
  })
  const base = ["--profile", "profile.json", "--config", "config.json"]
  const primary = await run([...base, "--screen-primary"])
  assert.equal(primary.code, 1)
  assert.match(primary.stderr, /screen capture requires --combined-pilot --auto-context/)
  const multiple = await run([...base, "--screen-primary", "--screen-display", ":94"])
  assert.equal(multiple.code, 1)
  assert.match(multiple.stderr, /choose exactly one source/)
})

test("augment observations keep source PTS and never reopen the economy guard", async () => {
  const { ocr, detector, rows, done, ocrAt, shopAt } = controlledReplay(250, 0, null, true)
  const reading = value => ({ status: "observed", value, evidence_ids: ["augment-pts-90017"], reason: null })
  const offer = reading(Array.from({ length: 3 }, () => ({
    identity: reading({ id: null, display_name: "Sword Overflow" }), reroll_available: reading(false),
  })))
  try {
    shopAt(0, 0, 17, { context: ownPlanning })
    ocrAt(0, 0, 4)
    const context = { view: "self", phase: "occluded", eligible: false, reason: "augment_offer", evidence: ["augment_offer"] }
    shopAt(1, 17, 34, { context, augmentOffer: offer })
    ocrAt(1, 17, 23)
    shopAt(2, 34, null, { context, augmentOffer: offer })
  } finally {
    ocr.finish()
    detector.finish()
    await done
  }
  assert.deepEqual(rows.filter(row => row.type === "augmentObservation").map(row => [row.frame, row.pts, row.augmentOffer]),
    [[1, 90017, offer], [2, 90034, offer]])
  assert.deepEqual(rows.filter(row => row.type === "suggestion").map(row => row.at.frame), [0])
  assert.ok(rows.some(row => row.type === "invalidate" && row.reason === "context_augment_offer"))
  assert.ok(rows.some(row => row.type === "staleOcrDropped" && row.frame === 1 && row.reason === "context_augment_offer"))
})
