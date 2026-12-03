import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"
import { reviewBenchPlacement } from "./benchPlacementReview.js"

const example = JSON.parse(readFileSync(new URL("../data/fixtures/vod-input-v1.example.json", import.meta.url)))
const observed = (value, id = "frame-60") => ({ status: "observed", value, evidence_ids: [id] })

function placement() {
  const input = structuredClone(example)
  const snapshot = input.snapshots[0]
  const selected = { track_id: "bard-1", kind: observed("champion"),
    identity: observed({ id: "bard" }), position: observed({ zone: "bench", slot: 2 }) }
  const bench = { owner_id: observed(input.match.pov_player_id), enumeration: "partial", units: [selected] }
  const board = { owner_id: observed(input.match.pov_player_id), enumeration: "partial", units: [] }
  snapshot.self.bench = observed(bench)
  snapshot.self.board = observed(board)
  const target = { zone: "board", row: 1, col: 1 }
  const review = { snapshotId: snapshot.id, benchSlot: 2, trackId: "bard-1", unitId: "bard",
    emptyTarget: observed(target), capacity: observed({ used: 6, limit: 7 }) }
  return { input, snapshot, selected, bench, board, review }
}

test("reviews one placement onto a witnessed empty tile with observed free capacity", () => {
  const { input, snapshot, review } = placement()
  assert.deepEqual(reviewBenchPlacement(input, review), {
    type: "candidate", action: "bench_to_board", at: snapshot.at, snapshotId: snapshot.id,
    trackId: "bard-1", unitId: "bard", from: { zone: "bench", slot: 2 },
    to: { zone: "board", row: 1, col: 1 }, evidenceIds: ["frame-60"],
  })
})

test("an opponent placement or combat view cannot issue a candidate", () => {
  for (const [field, value] of [["view", "scout"], ["phase", "combat"]]) {
    const { input, snapshot, review } = placement()
    snapshot[field] = observed(value)
    assert.equal(reviewBenchPlacement(input, review).reason, "not_self_planning")
  }
})

test("rejects insufficient, missing or stale capacity and destination evidence", () => {
  for (const change of [
    ({ review }) => { review.capacity = observed({ used: 7, limit: 7 }) },
    ({ review }) => { review.capacity = observed({ used: 6, limit: 7 }, "frame-61") },
    ({ review }) => { delete review.emptyTarget },
    ({ review }) => { review.emptyTarget = observed({ zone: "board", row: 1, col: 1 }, "frame-61") },
  ]) {
    const state = placement()
    change(state)
    assert.equal(reviewBenchPlacement(state.input, state.review).type, "abstain")
  }
})

test("rejects conflicting owner, source slot and occupied destination", () => {
  for (const change of [
    ({ board }) => { board.owner_id = observed("other") },
    ({ bench, selected }) => { bench.units.push({ ...selected, track_id: "different" }) },
    ({ board, selected, review }) => { board.units.push({ ...selected, track_id: "other",
      position: observed(review.emptyTarget.value) }) },
    ({ selected }) => { selected.position = observed({ zone: "bench", slot: 3 }) },
  ]) {
    const state = placement()
    change(state)
    assert.equal(reviewBenchPlacement(state.input, state.review).type, "abstain")
  }
})
