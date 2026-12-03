import assert from "node:assert/strict"
import test from "node:test"
import { augmentCandidates } from "./augmentCandidates.js"

const observed = value => ({ status: "observed", value, evidence_ids: ["panel-100"] })
const context = { frame: 10, pts: 100, timeBase: [1, 90000], view: "self", phase: "occluded",
  eligible: false, reason: "augment_offer" }

function observation() {
  return { frame: context.frame, pts: context.pts, timeBase: context.timeBase,
    augmentOffer: observed(["Belt Overflow", "Sword Overflow", "Mad Science"].map((display_name, i) => ({
      identity: observed({ id: null, display_name }), reroll_available: observed(i === 1),
    }))) }
}

test("selects among the observed offers and only offers a verified unused reroll", () => {
  assert.deepEqual(augmentCandidates(observation(), context).map(({ action, slot }) => [action, slot]), [
    ["augment_selection", 1], ["augment_selection", 2], ["augment_reroll", 2], ["augment_selection", 3],
  ])
})

test("does not offer an action for a hidden, stale or unconfirmed panel", () => {
  const hidden = observation()
  hidden.augmentOffer = { status: "untested", value: null, evidence_ids: [] }
  assert.deepEqual(augmentCandidates(hidden, context), [])
  assert.deepEqual(augmentCandidates(observation(), { ...context, pts: 99 }), [])
  assert.deepEqual(augmentCandidates(observation(), { ...context, reason: "transition" }), [])
  assert.deepEqual(augmentCandidates(observation(), { ...context, eligible: true }), [])
  assert.deepEqual(augmentCandidates(observation(), { ...context, timeBase: [1, 1000] }), [])
})

test("abstains on an unidentified card and treats an unknown reroll as unavailable for advice", () => {
  const a = observation()
  a.augmentOffer.value[0].identity = { status: "untested", value: null }
  a.augmentOffer.value[1].reroll_available = { status: "untested", value: null }
  a.augmentOffer.value[2].identity.evidence_ids = ["unrelated"]
  assert.deepEqual(augmentCandidates(a, context).map(({ action, slot }) => [action, slot]), [["augment_selection", 2]])
})
