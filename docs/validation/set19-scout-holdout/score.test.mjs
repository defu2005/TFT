import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import test from "node:test"

import { ownerToPilot, profileToOwner, score, verifiedImageLabels, verifyVisualMove } from "./score.mjs"

const labels = JSON.parse(readFileSync(new URL("./holdout.json", import.meta.url)))

test("existing owner labels flip only the row, including asymmetric cells", () => {
  assert.deepEqual(ownerToPilot(0, 0), { row: 3, col: 0 })
  assert.deepEqual(ownerToPilot(0, 6), { row: 3, col: 6 })
  assert.deepEqual(ownerToPilot(3, 0), { row: 0, col: 0 })
  assert.deepEqual(ownerToPilot(3, 6), { row: 0, col: 6 })
  assert.deepEqual(ownerToPilot(2, 1), { row: 1, col: 1 })
  assert.throws(() => ownerToPilot(2, 7), /board tile/)
})

test("camera rotation maps a right-side front crop to the far owner's left", () => {
  assert.deepEqual(profileToOwner(0, 6, "rot180"), { row: 3, col: 0 })
  assert.deepEqual(profileToOwner(2, 5, "rot180"), { row: 1, col: 1 })
  assert.deepEqual(profileToOwner(3, 0, "normal"), { row: 3, col: 0 })
  const path = process.env.TFT_SCOUT_UN33D_PROFILE
  if (path) {
    const profile = JSON.parse(readFileSync(path))
    const view = profile.views.find(item => item.owner === "opponent-blue")
    const gragas = view.cells.find(cell => cell.offers.gragas)
    assert.ok(gragas.box[0] > .5)
    assert.deepEqual(profileToOwner(gragas.row, gragas.col, view.orientation), { row: 3, col: 0 })
  }
})

test("frozen real scout frame 556: Graves is front center, Braum is back-right on screen", () => {
  const frame = labels.frames.find(row => row.frame === 556)
  assert.equal(frame.pts, 94943970)
  assert.deepEqual(frame.units.find(unit => unit.champion === "braum" && unit.zone === "board").foot_px, [1072, 268])
  const path = process.env.TFT_SCOUT_FRAME_556
  if (path) {
    const bytes = readFileSync(path)
    assert.equal(createHash("sha256").update(bytes).digest("hex"), frame.png_sha256)
  }
  assert.deepEqual(verifiedImageLabels(frame), [
    { id: "graves", row: 3, col: 3 },
    { id: "braum", row: 1, col: 2 },
  ])
})

const timeBase = [1, 90000]
const firstPts = 1000
const frame = (n, view = "scouting") => ({
  type: "contextObservation", frame: n, pts: firstPts + 1500 * n,
  timeBase, mediaTimeMs: n * 1000 / 60, view, phase: "planning", eligible: view === "self",
})
const board = (n, value = {}) => ({ ...frame(n), type: "boardObservation", boardObservation: value })
const move = (before, after) => ({
  owner: "A", id: "varus", from: { row: 0, col: 1 }, to: { row: 1, col: 5 },
  beforeAt: frame(before), afterAt: frame(after),
})
const manifest = {
  source: { first_pts: firstPts, time_base: "1/90000", frame_count: 31 },
  frames: [2, 5, 8, 10, 11, 30].map(n => ({ frame: n, pts: frame(n).pts })),
  cases: [{
    id: "synthetic-move", scout_intervals: [[2, 8], [8, 10]], self_frames: [10],
    evidence_frames: [2, 8], expected_position_delta: 1, expected_new_position_suggestions: 1,
    move: { owner: "A", id: "varus", from: { row: 3, col: 1 }, to: { row: 2, col: 5 },
      before_frames: [2, 5], after_frames: [8, 10], guard_28: true },
    suggestion_window: [10, 30],
  }],
}
function fullBoard(row, col) {
  const observed = value => ({ status: "observed", value, evidence_ids: ["synthetic"] })
  const unit = (row, col) => observed({ zone: "board", row, col, calibration_id: "synthetic" })
  return {
    owner: "A",
    opponent_board: observed({ owner_id: observed("A"), enumeration: "complete", units: [
      { identity: observed({ id: "varus" }), position: unit(row, col) },
    ] }),
    empty_cells: Array.from({ length: 28 }, (_, i) => i)
      .filter(i => i !== row * 7 + col).map(i => unit(Math.floor(i / 7), i % 7)),
  }
}
const trace = () => [
  { type: "validationSource", kind: "synthetic" },
  ...[2, 5, 8, 10, 11, 30].flatMap(n => [frame(n, n >= 10 ? "self" : "scouting"), board(n, n === 2 ? fullBoard(0, 1) : n === 8 ? fullBoard(1, 5) : {})]),
  { ...frame(8), type: "scoutMove", moves: [move(2, 8)] },
  { type: "suggestion", action: "position", opponentId: "A", scoutEvidence: move(2, 8),
    at: frame(11), contextAt: frame(11, "self"), emittedAtMediaMs: frame(11).mediaTimeMs, stateRevision: 1 },
]

test("synthetic positive checks move endpoints and placement timing", () => {
  assert.equal(score(manifest, trace()).cases[0].status, "pass")
  const incomplete = trace()
  incomplete.find(row => row.type === "boardObservation" && row.frame === 2).boardObservation.empty_cells.pop()
  assert.equal(score(manifest, incomplete).cases[0].status, "fail")
  const wrong = trace()
  wrong.at(-2).moves[0].to.col = 1
  assert.equal(score(manifest, wrong).cases[0].status, "fail")
  const early = trace()
  early.at(-1).emittedAtMediaMs = frame(8).mediaTimeMs
  assert.equal(score(manifest, early).cases[0].status, "fail")
  const late = trace()
  late.at(-1).emittedAtMediaMs = frame(30).mediaTimeMs
  assert.equal(score(manifest, late).cases[0].status, "fail")
  assert.equal(score(manifest, [...trace(), trace().at(-1)]).cases[0].status, "fail")
})

test("a boardless trace is unscored and a wrong source clock is rejected", () => {
  assert.equal(score(manifest, trace().filter(row => row.type === "contextObservation")).cases[0].status, "unscored")
  const wrong = trace()
  wrong.find(row => row.type === "contextObservation").pts++
  assert.throws(() => score(manifest, wrong), /PTS/)
})

test("manual movement with partial rosters stays below the 28-cell guard", () => {
  const partial = structuredClone(manifest)
  partial.cases[0].move.guard_28 = false
  const clean = trace().slice(0, -2)
  assert.equal(score(partial, clean).cases[0].status, "pass")
  assert.equal(score(partial, trace()).cases[0].status, "fail")
})

test("Bard evidence preserves a bench slot and maps only the board destination", () => {
  const labels = JSON.parse(readFileSync(new URL("./k3soju-bard-bench.json", import.meta.url)))
  const before = labels.frames.find(frame => frame.frame === 135)
  const after = labels.frames.find(frame => frame.frame === 285)
  assert.equal(before.pts, 498160440)
  assert.equal(after.pts, 498385440)
  assert.equal(before.units[0].bench_slot, 2)
  assert.deepEqual(verifiedImageLabels(before), [])
  assert.deepEqual(verifiedImageLabels(after), [{ id: "bard", row: 1, col: 1 }])
  const report = score(labels, []).cases[0]
  assert.deepEqual(report.visualPlacement, {
    kind: "bench_to_board", owner: "blue-arrow-r47", champion: "bard", round: "4-7",
    from: { zone: "bench", slot: 2 }, to: { zone: "board", row: 1, col: 1 },
    before: { frame: 135, pts: 498160440 }, after: { frame: 285, pts: 498385440 },
  })
  assert.equal(report.status, "unscored")
  after.empty_bench_slots = []
  assert.throws(() => score(labels, []), /placement.*vacancy/)

})

test("real consecutive PNG labels prove Braum's front-row move and both vacancies", () => {
  const labels = JSON.parse(readFileSync(new URL("./k3soju-braum-move.json", import.meta.url)))
  const frames = new Map(labels.frames.map(frame => [frame.frame, frame]))
  const expected = labels.cases[0].move
  const result = verifyVisualMove(expected, frames)
  assert.deepEqual(result, {
    owner: "grass-green-lamps-r47", champion: "braum", from: { row: 3, col: 3 }, to: { row: 3, col: 4 },
    before: { frame: 288, pts: 912835440 }, after: { frame: 289, pts: 912836970 },
    round: "4-7", guard28: false,
  })
  frames.get(289).empty_cells = []
  assert.throws(() => verifyVisualMove(expected, frames), /vacancy/)
})

test("a locked positioning case verifies the self tile and a witnessed empty destination", () => {
  const locked = structuredClone(manifest)
  locked.cases[0].position = {
    unit: "galio", from: { row: 0, col: 4 }, to: { row: 0, col: 3 },
    condition: "if_facing_scouted_opponent",
  }
  const rows = trace()
  const suggestion = rows.at(-1)
  const at = frame(11, "self")
  const source = { zone: "board", row: 3, col: 4 }
  const target = { zone: "board", row: 3, col: 3 }
  const observed = value => ({ status: "observed", value, evidence_ids: ["synthetic"] })
  Object.assign(suggestion, {
    unitId: "galio", from: source, to: target, condition: "if_facing_scouted_opponent", selfBoardAt: at,
  })
  const self = rows.find(row => row.type === "boardObservation" && row.frame === at.frame).boardObservation
  self.owner = "self"
  self.self = { board: observed({ owner_id: observed("self"), units: [
    { identity: observed({ id: "galio" }), position: observed(source) },
  ] }) }
  self.empty_cells = [observed(target)]
  assert.equal(score(locked, rows).cases[0].status, "pass")
  suggestion.to = { ...target, col: 5 }
  assert.equal(score(locked, rows).cases[0].status, "fail")
  suggestion.to = target
  self.empty_cells = []
  assert.equal(score(locked, rows).cases[0].status, "fail")
  self.empty_cells = [observed(target)]
  suggestion.selfBoardAt = { ...at, pts: at.pts + 1 }
  assert.equal(score(locked, rows).cases[0].status, "fail")
  const beforeScoutMove = frame(5, "self")
  const context = rows.find(row => row.type === "contextObservation" && row.frame === beforeScoutMove.frame)
  Object.assign(context, beforeScoutMove)
  rows.find(row => row.type === "boardObservation" && row.frame === beforeScoutMove.frame).boardObservation = self
  suggestion.selfBoardAt = beforeScoutMove
  assert.equal(score(locked, rows).cases[0].status, "fail")
})
