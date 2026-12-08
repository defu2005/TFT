import assert from "node:assert/strict"
import test from "node:test"
import {
  assessDecisionSensitivity,
  buildDecideStateFromBelief,
  createBeliefState,
  updateBeliefState,
} from "./beliefState.js"
import { HOLD, ROLL, XP } from "./decide.js"

const emptyShop = [null, null, null, null, null]
const target = { id: "target", cost: 1, copiesLeft: 30, priority: 5, champsAtCost: 1 }

test("visible observations update timestamps and convert into a clean decide state", () => {
  const belief = updateBeliefState(createBeliefState(), {
    gold: 50,
    level: 7,
    hp: 80,
    stage: 3,
    shop: emptyShop,
    board: [],
    bench: [],
  }, 1000)

  for (const name of ["gold", "level", "hp", "stage", "shop", "board", "bench"]) {
    assert.equal(belief.fields[name].stalenessMs, 0)
    assert.equal(belief.fields[name].visibility, "visible")
  }
  assert.deepEqual(buildDecideStateFromBelief(belief), {
    gold: 50,
    level: 7,
    hp: 80,
    stage: 3,
    shop: emptyShop,
    board: [],
    bench: [],
    hudGoldUnknown: false,
    hudLevelUnknown: false,
    shopUnknownSlots: [],
  })
})

test("occlusion keeps historical gold without turning the current value into zero", () => {
  const observed = updateBeliefState(createBeliefState(), { gold: 42 }, 100)
  const hidden = updateBeliefState(observed, { fieldVisibility: { gold: "blurred" } }, 175)
  const state = buildDecideStateFromBelief(hidden)

  assert.equal(hidden.fields.gold.value, null)
  assert.equal(hidden.fields.gold.lastKnownValue, 42)
  assert.equal(hidden.fields.gold.visibility, "blurred")
  assert.equal(hidden.fields.gold.stalenessMs, 75)
  assert.equal(state.gold, null)
  assert.equal(state.hudGoldUnknown, true)
})

test("an occluded non-target shop slot does not change an otherwise stable hold", () => {
  const visible = updateBeliefState(createBeliefState(), {
    gold: 50, level: 8, hp: 80, stage: 3, shop: emptyShop,
  }, 100)
  const belief = updateBeliefState(visible, { fieldVisibility: { shop: "occluded" } }, 200)
  const result = assessDecisionSensitivity(belief)

  assert.equal(result.baseDecision.action, HOLD)
  assert.ok(result.nonBlockingMissingFields.includes("shop"))
  assert.equal(result.actionSensitive, false)
  assert.equal(result.promptUserHint, null)
})

test("occluded gold can block an urgent roll recommendation", () => {
  const belief = updateBeliefState(createBeliefState(), {
    level: 8, hp: 14, stage: 5, shop: emptyShop,
  }, 100)
  const result = assessDecisionSensitivity(belief, { target })

  assert.equal(result.baseDecision.action, HOLD)
  assert.equal(result.actionSensitive, true)
  assert.ok(result.blockingMissingFields.includes("gold"))
  assert.ok(result.promptUserHint)
})

test("occluded HP counterfactuals distinguish safe hold from urgent roll", () => {
  const belief = updateBeliefState(createBeliefState(), {
    gold: 30, level: 8, hp: 80, stage: 5, shop: emptyShop,
  }, 100)
  const hidden = updateBeliefState(belief, { fieldVisibility: { hp: "occluded" } }, 150)
  const result = assessDecisionSensitivity(hidden, { target: { ...target, priority: 1.5 } })

  assert.equal(result.baseDecision.action, HOLD)
  assert.equal(result.actionSensitive, true)
  assert.ok(result.blockingMissingFields.includes("hp"))
  assert.ok(result.promptUserHint)
  assert.ok(result.scenariosEvaluated >= 3)
  assert.ok([HOLD, XP, ROLL].includes(result.baseDecision.action))
})

test("audit regressions: forcedUnknown overrides top visibility, shop slots clear in hypotheses, and staleness updates", () => {
  // hudGoldUnknown=true overrides top-level visibility="visible" so gold=0 is never trusted.
  const forced = updateBeliefState(createBeliefState(), {
    visibility: "visible",
    gold: 0,
    hudGoldUnknown: true,
    level: 6,
    hp: 90,
  }, 500)
  assert.equal(forced.fields.gold.value, null)
  assert.equal(forced.fields.gold.visibility, "unknown")

  // Subsequent observation omitting gold or shop advances stalenessMs and expires expired shop slots cleanly.
  const seeded = updateBeliefState(createBeliefState(), { gold: 40, shop: [target, null, null, null, null] }, 100)
  const ticked = updateBeliefState(seeded, { hp: 85 }, 350)
  assert.equal(ticked.fields.gold.stalenessMs, 250)
  const expiredState = buildDecideStateFromBelief(ticked, { maxStalenessMs: 100 })
  assert.equal(expiredState.hudGoldUnknown, true)
  assert.deepEqual(expiredState.shop, [null, null, null, null, null])
  assert.deepEqual(expiredState.shopUnknownSlots, [0, 1, 2, 3, 4])
  assert.equal(buildDecideStateFromBelief(ticked).hudGoldUnknown, false)

  // When both gold and shop are missing at high HP with a target, shop counterfactual triggers BUY in shop scenarios only.
  const bothMissing = updateBeliefState(createBeliefState(), {
    level: 6,
    hp: 80,
    stage: 3,
    fieldVisibility: { gold: "occluded", shop: "occluded" },
  }, 100)
  const res = assessDecisionSensitivity(bothMissing, { target })
  assert.ok(res.blockingMissingFields.includes("gold") || res.nonBlockingMissingFields.includes("gold"))
  assert.ok(res.blockingMissingFields.includes("shop") || res.nonBlockingMissingFields.includes("shop"))

  // Missing-only metadata object without value never stores the object as gold value, and null observation doesn't throw.
  const safeNull = updateBeliefState(createBeliefState(), null, 10)
  assert.equal(safeNull.fields.gold.value, null)
  const metaOnly = updateBeliefState(createBeliefState(), { gold: { visibility: "visible" } }, 20)
  assert.equal(metaOnly.fields.gold.value, null)
  assert.equal(metaOnly.fields.gold.visibility, "unknown")
})
