// Check explicit cell coverage in a frozen source manifest before scoring a trace.
import { readFileSync } from "node:fs"
import { pathToFileURL } from "node:url"
import { ownerToPilot, verifyVisualMove } from "./score.mjs"

export function auditBoard(frame) {
  const occupied = (frame.units ?? []).filter(unit => unit.zone === "board")
  const empty = frame.empty_cells ?? []
  const unknown = frame.unknown_cells ?? []
  const seen = new Set()
  for (const cell of [...occupied, ...empty, ...unknown]) {
    const { row, col } = ownerToPilot(cell.row, cell.col)
    const key = row * 7 + col
    if (seen.has(key)) throw new Error(`Frame ${frame.frame}: duplicate tile ${cell.row},${cell.col}`)
    if (!cell.evidence?.trim()) throw new Error(`Frame ${frame.frame}: missing cell evidence`)
    seen.add(key)
  }
  if (seen.size !== 28) throw new Error(`Frame ${frame.frame}: expected 28 explicit cell states`)
  if (occupied.some(cell => cell.identity_status !== "observed" || !cell.champion?.trim())) {
    throw new Error(`Frame ${frame.frame}: occupied cell lacks confirmed identity`)
  }
  const coverage = unknown.length ? "partial" : "complete"
  if (frame.board_coverage && frame.board_coverage !== coverage) {
    throw new Error(`Frame ${frame.frame}: declared board coverage differs from cell states`)
  }
  return { known: occupied.length + empty.length, unknown: unknown.length }
}

export function auditMove(move, before, after) {
  const from = ownerToPilot(move.from.row, move.from.col)
  const to = ownerToPilot(move.to.row, move.to.col)
  if (from.row > 1 || to.row > 1 || from.col === to.col) {
    throw new Error("Expected a rear row column change")
  }
  const beforeBoard = auditBoard(before)
  const afterBoard = auditBoard(after)
  return verifyVisualMove({
    ...move,
    last_old_frame: before.frame,
    first_new_frame: after.frame,
    guard_28: beforeBoard.known === 28 && afterBoard.known === 28,
  }, new Map([[before.frame, before], [after.frame, after]]))
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const manifest = JSON.parse(readFileSync(process.argv[2], "utf8"))
  const labels = new Map(manifest.frames.map(frame => [frame.frame, frame]))
  if (labels.size !== manifest.frames.length) throw new Error("Duplicate evidence frame")
  for (const frame of labels.values()) {
    console.log(JSON.stringify({ frame: frame.frame, view: frame.view, ...auditBoard(frame) }))
  }
  for (const candidate of manifest.candidates) {
    const before = labels.get(candidate.before_frame)
    const after = labels.get(candidate.after_frame)
    const home = labels.get(candidate.home_frame)
    if (!before || !after || before.frame >= after.frame ||
        (candidate.home_frame != null && (home?.view !== "self" || home.frame <= after.frame))) {
      throw new Error(`${candidate.id}: invalid candidate evidence references`)
    }
    const result = candidate.visual_move ? auditMove(candidate.visual_move, before, after) : { guard28: false }
    console.log(JSON.stringify({ candidate: candidate.id, ...result, missing: candidate.missing }))
  }
}
