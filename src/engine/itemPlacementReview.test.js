import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"
import { reviewItemPlacement } from "./itemPlacementReview.js"

const source = JSON.parse(readFileSync(
  new URL("../data/fixtures/set19-holdout-k3soju-equip-craft/input.json", import.meta.url)
))
const sword = { id: null, display_name: "B.F. Sword" }
const deathblade = { id: null, display_name: "Deathblade" }
const target = { zone: "board", row: 3, col: 6, calibration_id: "test-grid" }

function reviewed(frame = 3750) {
  const input = structuredClone(source)
  const snapshot = input.snapshots.find(snapshot => snapshot.at.frame === frame)
  input.data_kind = "synthetic"
  input.match.set.status = "observed"
  const observed = value => ({ status: "observed", value, evidence_ids: [`frame-${frame}`], reason: null })
  const board = snapshot.self.board.value
  const unit = board.units[0]
  unit.identity = observed({ id: null, display_name: "Vayne" })
  unit.position = observed(target)
  snapshot.phase = observed("planning")
  const review = { snapshotId: snapshot.id, inventorySlot: frame === 3750 ? 6 : 3, trackId: unit.track_id }
  return { input, snapshot, review, unit, board, observed, slot: snapshot.self.item_inventory.value.occupied_slots }
}

test("reviews a same-frame sword equip and same-component craft on the specified tile", () => {
  for (const [frame, action, result] of [[3750, "equip", sword], [3825, "craft", deathblade]]) {
    const { input, snapshot, review } = reviewed(frame)
    assert.deepEqual(reviewItemPlacement(input, review), {
      type: "candidate", action, snapshotId: snapshot.id, at: snapshot.at,
      inventorySlot: review.inventorySlot, item: sword, trackId: review.trackId,
      unit: { id: null, display_name: "Vayne" }, to: target, result, evidenceIds: [`frame-${frame}`],
    })
  }
})

test("real snapshots abstain until target and planning evidence is available", () => {
  assert.equal(reviewItemPlacement(source, { snapshotId: "equipment-3750", inventorySlot: 6,
    trackId: "vayne-back-right" }).reason, "target_unconfirmed")
  assert.equal(reviewItemPlacement(source, { snapshotId: "equipment-3825", inventorySlot: 3,
    trackId: "vayne-back-right" }).reason, "not_self_planning")
  const combat = JSON.parse(readFileSync(new URL("../data/fixtures/set19-holdout-k3soju-items/input.json", import.meta.url)))
  assert.equal(reviewItemPlacement(combat, { snapshotId: "items-1380", inventorySlot: 2,
    trackId: "unknown" }).reason, "not_self_planning")
})

test("rejects stale inventory, unknown or occupied target, and moved review snapshots", () => {
  const cases = [
    ({ slot, review }) => { slot[review.inventorySlot].evidence_ids = ["frame-3785"] },
    ({ slot, review }) => { delete slot[review.inventorySlot] },
    ({ unit, observed }) => { unit.position = observed({ ...target, col: 7 }) },
    ({ unit }) => { unit.identity.evidence_ids.push("frame-3785") },
    ({ board, unit }) => { board.units.push({ ...unit, track_id: "second" }) },
    ({ board, observed }) => { board.owner_id = observed("another-player") },
    ({ snapshot }) => { snapshot.at.pts++ },
  ]
  for (const change of cases) {
    const state = reviewed()
    change(state)
    assert.equal(reviewItemPlacement(state.input, state.review).type, "abstain")
  }
})

test("passes only the witnessed Set 19 sword placements and refuses unknown item capacity", () => {
  const cases = [
    ({ input }) => { input.match.set.value = "18" },
    ({ input }) => { input.match.patch.value = "19.2" },
    ({ unit, observed }) => { unit.identity = observed({ id: "braum", display_name: "Braum" }) },
    ({ snapshot, observed }) => { snapshot.phase = observed("combat") },
    ({ unit }) => { unit.items = { status: "obscured", value: null, evidence_ids: [] } },
    ({ unit, observed }) => { unit.items = observed([observed(sword), observed(sword), observed(sword)]) },
    ({ unit, observed }) => { unit.items = observed([observed(deathblade)]) },
    ({ slot, review, observed }) => { slot[review.inventorySlot] = observed(deathblade) },
  ]
  for (const change of cases) {
    const state = reviewed()
    change(state)
    assert.equal(reviewItemPlacement(state.input, state.review).type, "abstain")
  }
})
