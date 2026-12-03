import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import { cellCoverage } from "./coverage.mjs"

function frozen(name, frame) {
  const manifest = JSON.parse(readFileSync(new URL(name, import.meta.url), "utf8"))
  return manifest.frames.find(label => label.frame === frame)
}

test("fully enumerated labels retain coordinates and distinguish unresolved identity from cover", () => {
  const result = cellCoverage(frozen("k3soju-two-owners-45.json", 210))
  assert.equal(result.cells.length, 28)
  assert.equal(result.known, 20)
  assert.deepEqual(result.unknownByReason, {
    identity_unresolved: 1, model_or_boundary_ambiguous: 5, effect_occlusion: 2,
  })
  const braum = result.cells.find(cell => cell.row === 2 && cell.col === 3)
  assert.equal(braum.champion, "braum")
  assert.equal(braum.state, "occupied")
})

test("legacy sparse frames retain uncertainty on unlabelled tiles", () => {
  const result = cellCoverage(frozen("holdout.json", 614))
  assert.equal(result.cells.length, 28)
  const obscured = result.cells.find(cell => cell.row === 0 && cell.col === 3)
  assert.equal(obscured.state, "unknown")
  assert.equal(obscured.reason, "identity_obscured")
  assert.ok(result.unknownByReason.unlabelled > 0)
})

test("explicit grid gaps and unclassified evidence fail the coverage audit", () => {
  const frame = frozen("k3soju-two-owners-45.json", 210)
  const badReason = structuredClone(frame)
  badReason.unknown_cells[0].evidence = "No defined reason"
  assert.throws(() => cellCoverage(badReason), /unclassified/)
  frame.unknown_cells.pop()
  assert.throws(() => cellCoverage(frame), /28 explicit/)
})
