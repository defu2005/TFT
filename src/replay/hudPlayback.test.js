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

async function replay(startupMs, samples) {
  const emitted = []
  const maxAgeMs = 1000
  await replayHud({
    ocr: worker(startupMs, samples),
    detector: worker(0, [change]),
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
