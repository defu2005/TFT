import assert from "node:assert/strict"
import { spawn, spawnSync } from "node:child_process"
import { readFileSync } from "node:fs"
import test from "node:test"
import { fileURLToPath } from "node:url"
import { replayHud } from "../../scripts/replay-set19-hud.js"
import { createHudRollDecider } from "./realtimeReplay.js"

const config = JSON.parse(readFileSync(new URL("../data/fixtures/set19-live-roll/config.json", import.meta.url)))
const replayEntry = fileURLToPath(new URL("../../scripts/replay-set19-hud.js", import.meta.url))
const maxAgeMs = 250
const hud = {
  set: 19, patch: "19.1", hudDetected: true,
  frame: 300, pts: 1889033000, mediaTimeMs: 5000, scheduledAtMs: 10_000,
  gold: 49, hp: 82, level: 8, stage: 4, round: 5,
  xp: { current: 8, needed: 68 }, rerollPrice: 2,
  shopSlots: Array.from({ length: 5 }, (_, i) => ({ id: `champion-${i}`, cost: 3, price: 3 })),
}

test("the replay entry point names the required planning clip", () => {
  const result = spawnSync(process.execPath, [replayEntry], { encoding: "utf8" })
  assert.notEqual(result.status, 0)
  assert.match(result.stderr, /--planning-clip/)
  assert.match(result.stderr, /--rust-shop-guard/)
})

test("fresh HUD roll expires on the media clock and rejects a reading at the age limit", () => {
  const decide = createHudRollDecider(config, { now: () => 10_000, assumeBenchSpace: true, maxAgeMs })
  const fresh = decide(hud)
  assert.equal(fresh.action, "roll")
  assert.equal(fresh.lagMs, 0)
  assert.equal(fresh.validUntilMediaMs, hud.mediaTimeMs + maxAgeMs)
  const stillFresh = createHudRollDecider(config, {
    now: () => hud.scheduledAtMs + maxAgeMs - 1, assumeBenchSpace: true, maxAgeMs,
  })
  assert.equal(stillFresh(hud).action, "roll")
  assert.equal(stillFresh(hud).validUntilMediaMs, 5250)
  const expired = createHudRollDecider(config, {
    now: () => hud.scheduledAtMs + maxAgeMs, assumeBenchSpace: true, maxAgeMs,
  })
  assert.equal(expired(hud).type, "abstain")
  assert.equal(expired(hud).reason, "state_expired_before_emit")
  assert.equal(expired(hud).validUntilMediaMs, null)
})

test("a second OCR sample at the same media time does not extend the suggestion TTL", { timeout: 4000 }, async () => {
  const pauseMs = 120
  const ocr = spawn(process.execPath, ["--input-type=module", "-e", `
    import { setTimeout as delay } from "node:timers/promises";
    const [pause, sample] = JSON.parse(process.argv[1]);
    const scheduledAtMs = Date.now();
    const line = JSON.stringify({ ...sample, scheduledAtMs });
    console.log(line);
    await delay(pause);
    console.log(line);
    await delay(800);
  `, JSON.stringify([pauseMs, { ...hud, frame: 0, pts: 90000, mediaTimeMs: 0 }])], { stdio: ["ignore", "pipe", "inherit"] })
  const emitted = []
  const started = performance.now()
  await replayHud({
    ocr,
    decide: createHudRollDecider(config, { assumeBenchSpace: true, maxAgeMs }),
    maxAgeMs,
    emit: row => emitted.push({ ...row, seenAtMs: performance.now() - started }),
  })
  const decisions = emitted.filter(row => ["suggestion", "suggestionRefresh"].includes(row.type))
  assert.deepEqual(decisions.map(row => [row.type, row.validUntilMediaMs]), [
    ["suggestion", maxAgeMs], ["suggestionRefresh", maxAgeMs],
  ])
  const [suggestion, refresh] = decisions
  assert.equal(refresh.stateRevision, suggestion.stateRevision)
  assert.equal(refresh.suggestionFrame, suggestion.at.frame)
  const expired = emitted.find(row => row.type === "invalidate" && row.reason === "state_expired")
  assert.ok(expired)
  const livedMs = expired.seenAtMs - suggestion.seenAtMs
  assert.ok(livedMs >= maxAgeMs - 80, `TTL ended early at ${livedMs} ms`)
  assert.ok(livedMs < maxAgeMs + pauseMs, `same-PTS OCR extended TTL to ${livedMs} ms`)
})
