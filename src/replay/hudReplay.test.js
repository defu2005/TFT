import assert from "node:assert/strict"
import fs from "node:fs"
import test from "node:test"
import { createHudRollDecider } from "./realtimeReplay.js"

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
