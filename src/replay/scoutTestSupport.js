export const observed = value => ({ status: "observed", value, evidence_ids: ["image"], reason: null })
export const position = (row, col, calibration_id = "grid") => ({ zone: "board", row, col, calibration_id })

export function boardEvent(frame, owner, units = [], { partial = false, self = false, matchId = "match",
  round = 3, calibration = "grid", blocked = false } = {}) {
  const cells = new Set(units.map(([, row, col]) => row * 7 + col))
  const roster = observed({ owner_id: observed(owner), enumeration: partial ? "partial" : "complete",
    units: units.map(([id, row, col]) => ({ kind: observed("champion"), identity: observed({ id }),
      position: observed(position(row, col, calibration)) })) })
  const boardObservation = { matchId, stage: 4, round, owner,
    empty_cells: partial ? [] : Array.from({ length: 28 }, (_, n) => n)
      .filter(n => !cells.has(n)).map(n => observed(position(Math.floor(n / 7), n % 7, calibration))),
    ...(self ? { self: { board: roster } } : { opponent_board: roster }) }
  return { frame, pts: 90000 + frame, mediaTimeMs: frame, timeBase: [1, 1000],
    context: { view: self ? "self" : "scouting", phase: blocked ? "combat" : "planning", eligible: self && !blocked },
    boardObservation }
}
