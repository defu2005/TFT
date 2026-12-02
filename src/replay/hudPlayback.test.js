import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { readFileSync } from "node:fs"
import test from "node:test"
import { replayHud } from "../../scripts/replay-set19-hud.js"
import { createHudRollDecider } from "./realtimeReplay.js"

const config = JSON.parse(readFileSync(new URL("../data/fixtures/set19-live-roll/config.json", import.meta.url)))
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

const change = {
  type: "shopChange", pts: 90150, frame: 9, mediaTimeMs: 150,
  arrivesAt: 150, shopVersion: 1, slot: 3, timeBase: [1, 1000],
}

async function replay(startupMs, samples, detectorEvents = [change]) {
  const emitted = []
  const maxAgeMs = 1000
  await replayHud({
    ocr: worker(startupMs, samples),
    detector: worker(0, detectorEvents),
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

test("covering the same shop withdraws the suggestion and requires newly captured OCR", {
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
    [[0, 0], [20, 0]])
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
