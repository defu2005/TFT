import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import { auditBoard, auditMove } from "./board-audit.mjs"
import { verifiedImageLabels } from "./score.mjs"

function board(frame, col, unresolved) {
  const units = [{ champion: "varus", zone: "board", identity_status: "observed", row: 3, col, evidence: "model" }]
  const empty_cells = []
  const unknown_cells = []
  for (let row = 0; row < 4; row++) {
    for (let c = 0; c < 7; c++) {
      if (row === 3 && c === col) continue
      const cells = unresolved && row === 3 && c === 5 ? unknown_cells : empty_cells
      cells.push({ row, col: c, evidence: "image" })
    }
  }
  return { frame, pts: frame * 1500, view: "scout", phase: "planning", round: "4-5",
    opponent: "A", units, empty_cells, unknown_cells }
}
const move = { id: "varus", owner: "A", from: { row: 3, col: 2 }, to: { row: 3, col: 5 } }

test("complete observations qualify with a rear row conversion and unchanged columns", () => {
  const result = auditMove(move, board(1, 2), board(2, 5))
  assert.equal(result.guard28, true)
  assert.deepEqual(result.from, { row: 0, col: 2 })
  assert.deepEqual(result.to, { row: 0, col: 5 })
})

test("unknown destination cannot stand in for a witnessed vacancy", () => {
  const before = board(1, 2, true)
  assert.deepEqual(auditBoard(before), { known: 27, unknown: 1 })
  assert.throws(() => auditMove(move, before, board(2, 5)), /vacancy/)
})

test("unknown cell elsewhere keeps a valid visible move below the guard", () => {
  const after = board(2, 5)
  after.unknown_cells.push(after.empty_cells.pop())
  assert.equal(auditMove(move, board(1, 2), after).guard28, false)
})

test("duplicate, missing and unresolved identities cannot be counted as known tiles", () => {
  const frame = board(1, 2)
  const last = frame.empty_cells.pop()
  assert.throws(() => auditBoard(frame), /28/)
  frame.unknown_cells.push(last)
  frame.empty_cells.push(last)
  assert.throws(() => auditBoard(frame), /duplicate/)
  frame.empty_cells.pop()
  frame.units[0].identity_status = "ambiguous"
  assert.throws(() => auditBoard(frame), /identity/)
})

test("opponent change, skipped phase and front row movement cannot qualify", () => {
  const after = board(2, 5)
  assert.throws(() => auditMove(move, board(1, 2), { ...after, opponent: "B" }), /owner/)
  assert.throws(() => auditMove(move, board(1, 2), { ...after, phase: "combat" }), /owner/)
  assert.throws(() => auditMove({ ...move, from: { row: 0, col: 2 } }, board(1, 2), after), /rear/)
})

test("frozen scout image keeps Graves left-of-image in the owner's right half", () => {
  const path = new URL("./k3soju-portal-26.json", import.meta.url)
  const manifest = JSON.parse(readFileSync(path, "utf8"))
  const before = manifest.frames.find(frame => frame.frame === 720)
  const after = manifest.frames.find(frame => frame.frame === 800)
  assert.deepEqual(auditBoard(before), { known: 20, unknown: 8 })
  assert.deepEqual(auditBoard(after), { known: 21, unknown: 7 })
  assert.deepEqual(verifiedImageLabels(before), [{ id: "graves", row: 3, col: 4 }])
  assert.deepEqual(verifiedImageLabels(after), [{ id: "graves", row: 2, col: 1 }])
})
