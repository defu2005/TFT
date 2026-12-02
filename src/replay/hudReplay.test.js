import assert from "node:assert/strict"
import fs from "node:fs"
import test from "node:test"
import * as replay from "./realtimeReplay.js"

const { createHudRollDecider } = replay

const config = JSON.parse(fs.readFileSync(new URL("../data/fixtures/set19-live-roll/config.json", import.meta.url)))
const hud = {
  set: 19, patch: "19.1", hudDetected: true,
  frame: 300, pts: 1889033000, mediaTimeMs: 5000, scheduledAtMs: 10_000,
  gold: 49, hp: 82, level: 8, stage: 4, round: 5,
  xp: { current: 8, needed: 68 }, rerollPrice: 2,
  shopSlots: Array.from({ length: 5 }, (_, i) => ({ id: `champion-${i}`, cost: 3, price: 3 })),
}

test("the HUD roll pilot uses fresh vision output and exposes its assumptions", () => {
  const decide = createHudRollDecider(config, { now: () => 10_040, assumeBenchSpace: true })
  const result = decide(hud)
  assert.equal(result.action, "roll")
  assert.equal(result.goldCost, 2)
  assert.equal(result.lagMs, 40)
  assert.equal(result.assumptions.benchSpace, "assumed")
  assert.equal(decide({ ...hud, rerollPrice: 0 }).goldCost, 0)
  assert.equal(decide({ ...hud, rerollPrice: null }).type, "abstain")
  assert.equal(decide({ ...hud, shopSlots: [null, ...hud.shopSlots.slice(1)] }).type, "abstain")
  assert.equal(decide({ ...hud, shopSlots: [{ kind: "empty" }, ...hud.shopSlots.slice(1)] }).action, "roll")
  const targetInShop = { ...hud, shopSlots: [{ id: "ekko", cost: 3, price: 3 }, ...hud.shopSlots.slice(1)] }
  assert.equal(decide(targetInShop).type, "abstain")
  assert.equal(decide({ ...hud, patch: "18.6" }).type, "abstain")
  assert.equal(decide({ ...hud, scheduledAtMs: 9_750 }).reason, "state_expired_before_emit")
  const strict = createHudRollDecider(config, { now: () => 10_040 })
  assert.equal(strict(hud).type, "abstain")
})

test("a purchase needs a fresh observed bench vacancy and an exact priced offer", () => {
  const decide = createHudRollDecider({ ...config, rollContext: {}, purchaseMode: "visible_bench" }, {
    now: () => 10_040, assumeBenchSpace: true,
  })
  const buyHud = { ...hud, stage: 1, round: 4, gold: 2, level: 3, benchFreeSlot: 4,
    shopSlots: [{ id: "ekko", cost: 3, price: 1 }, ...hud.shopSlots.slice(1)] }
  const result = decide(buyHud)
  assert.deepEqual([result.action, result.unitId, result.slot, result.goldCost], ["buy", "ekko", 1, 1])
  assert.equal(result.assumptions.benchFreeSlot, 4)
  assert.equal(decide({ ...buyHud, benchFreeSlot: null }).type, "abstain")
  assert.equal(decide({ ...buyHud, benchFreeSlot: 10 }).type, "abstain")
  assert.equal(decide({ ...buyHud, gold: 0 }).type, "abstain")
  assert.equal(decide({ ...buyHud, shopSlots: [{ ...buyHud.shopSlots[0], price: null }, ...hud.shopSlots.slice(1)] }).type, "abstain")
  assert.equal(decide({ ...buyHud, scheduledAtMs: 9_750 }).reason, "state_expired_before_emit")
})

test("combined HUD replay picks one eligible action in the configured order", () => {
  const xp = JSON.parse(fs.readFileSync(new URL("../data/fixtures/set19-live-xp/hud-config.json", import.meta.url)))
  const decide = replay.createHudCombinedDecider({
    actionOrder: ["buy", "xp", "roll"],
    buy: { ...config, rollContext: {}, purchaseMode: "visible_bench" },
    roll: config,
    xp,
  }, { now: () => 10_040 })
  const state = { ...hud, gold: 60, level: 7, stage: 4, xp: { current: 56, needed: 60 }, benchFreeSlot: 4 }
  const offer = { ...state, shopSlots: [{ id: "ekko", cost: 3, price: 3 }, ...state.shopSlots.slice(1)] }
  assert.equal(decide(offer).action, "buy")
  assert.equal(decide({ ...offer, benchFreeSlot: null }).action, "xp")
  assert.equal(decide(state).action, "xp")
  const roll = decide({ ...state, xp: null })
  assert.equal(roll.action, "roll")
  assert.equal(roll.assumptions.benchSpace, "observed")
  assert.equal(roll.assumptions.benchFreeSlot, 4)
  const abstain = decide({ ...state, benchFreeSlot: null, xp: null })
  assert.equal(abstain.type, "abstain")
  assert.deepEqual(abstain.actionReasons, {
    buy: "bench_vacancy_unobserved", xp: "xp_unobserved", roll: "bench_vacancy_unobserved",
  })
  assert.equal(decide({ ...offer, scheduledAtMs: 9_700 }).type, "abstain")
  assert.throws(() => replay.createHudCombinedDecider({ actionOrder: ["buy", "buy", "roll"] }), /order/)
})

test("combined planning windows reject old evidence at the end boundary", () => {
  const xp = JSON.parse(fs.readFileSync(new URL("../data/fixtures/set19-live-xp/hud-config.json", import.meta.url)))
  let clock = 10_040
  const combined = {
    actionOrder: ["buy", "xp", "roll"],
    buy: { ...config, rollContext: {}, purchaseMode: "visible_bench" },
    roll: config,
    xp,
    planningWindows: [{ startPts: hud.pts, endPts: hud.pts + 50_000 }],
  }
  const decide = replay.createHudCombinedDecider(combined, { now: () => clock })
  const input = { ...hud, benchFreeSlot: 4, timeBase: [1, 1_000_000] }
  assert.equal(decide({ ...input, pts: input.pts - 1 }).reason, "planning_window_unconfirmed")
  assert.equal(decide(input).validUntilMediaMs, 5050)
  clock = 10_050
  assert.equal(decide(input).reason, "planning_window_ended")
  assert.equal(decide({ ...input, pts: input.pts + 50_000 }).reason, "planning_window_unconfirmed")
  assert.throws(() => replay.createHudCombinedDecider(combined, { assumeBenchSpace: true }), /observed bench/)
})
