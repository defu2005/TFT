import assert from "node:assert/strict"
import test from "node:test"
import { ScoutBoardCache } from "./scoutBoard.js"

import { boardEvent } from "./scoutTestSupport.js"

test("a repeated opponent counts a confirmed move once across scout visits", () => {
  const cache = new ScoutBoardCache({ maxScoutAgeMs: 100 })
  assert.deepEqual(cache.observe(boardEvent(1, "a", [["varus", 0, 1]])).moves, [])
  cache.observe(boardEvent(2, "self", [], { self: true }))
  const move = cache.observe(boardEvent(3, "a", [["varus", 0, 5]])).moves[0]
  assert.deepEqual([move.owner, move.id, move.from.col, move.to.col, move.beforeAt.pts, move.afterAt.pts],
    ["a", "varus", 1, 5, 90001, 90003])
  assert.deepEqual(cache.observe(boardEvent(4, "a", [["varus", 0, 5]])).moves, [])
  assert.equal(cache.observe(boardEvent(2, "a", [["varus", 0, 1]])).reason, "board_out_of_order")
})

test("unknown cells and duplicate champions cannot manufacture a move", () => {
  const cache = new ScoutBoardCache({ maxScoutAgeMs: 100 })
  cache.observe(boardEvent(1, "a", [["varus", 0, 1]]))
  assert.deepEqual(cache.observe(boardEvent(2, "a", [], { partial: true })).moves, [])
  assert.deepEqual(cache.observe(boardEvent(3, "a", [["varus", 0, 1]])).moves, [])
  const pair = [["varus", 0, 1], ["varus", 0, 2]]
  cache.observe(boardEvent(4, "a", pair))
  assert.deepEqual(cache.observe(boardEvent(5, "a", [["varus", 0, 5], pair[1]])).moves, [])
})

test("opponent, match, round, calibration, and age isolate the comparison", () => {
  const cache = new ScoutBoardCache({ maxScoutAgeMs: 10 })
  cache.observe(boardEvent(1, "a", [["varus", 0, 1]]))
  const other = [["varus", 0, 5]]
  assert.deepEqual(cache.observe(boardEvent(3, "b", other)).moves, [])
  assert.deepEqual(cache.observe(boardEvent(16, "a", other)).moves, [])
  assert.deepEqual(cache.observe(boardEvent(17, "a", [["varus", 0, 1]], { calibration: "new" })).moves, [])
  assert.deepEqual(cache.observe(boardEvent(18, "a", other, { matchId: "other" })).moves, [])
  assert.deepEqual(cache.observe(boardEvent(19, "a", [["varus", 0, 1]], { matchId: "other", round: 4 })).moves, [])
})

test("combat evidence hidden by a transition clears cached scouting before return", () => {
  const cache = new ScoutBoardCache()
  cache.observe(boardEvent(1, "a", [["varus", 0, 1]]))
  cache.observe(boardEvent(2, "a", [["varus", 0, 5]]))
  assert.equal(cache.selected.owner, "a")
  cache.observe({ ...boardEvent(3, "a", [["varus", 0, 5]]),
    context: { view: "unknown", phase: "transition", evidence: ["transition", "combat"] } })
  cache.observe(boardEvent(4, "self", [["galio", 3, 4]], { self: true }))
  assert.equal(cache.selected, null)
  assert.equal(cache.boards.size, 0)
})
