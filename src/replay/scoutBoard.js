const observed = reading => reading?.status === "observed" && reading.evidence_ids?.length
  ? reading.value : null

function boardPosition(reading) {
  const pos = observed(reading)
  return pos?.zone === "board" && Number.isInteger(pos.row) && pos.row >= 0 && pos.row < 4 &&
    Number.isInteger(pos.col) && pos.col >= 0 && pos.col < 7 &&
    typeof pos.calibration_id === "string" && pos.calibration_id ? pos : null
}

const cellKey = ({ row, col }) => row * 7 + col

function normalizeBoard(record, kind) {
  const roster = observed(kind === "self" ? record.self?.board : record.opponent_board)
  if (observed(roster?.owner_id) !== record.owner || typeof record.owner !== "string" ||
      !record.owner || !Array.isArray(roster?.units) || !Array.isArray(record.empty_cells) ||
      !["complete", "partial"].includes(roster.enumeration)) return null
  const cells = new Map()
  const positions = new Map()
  let calibration
  function add(pos, id) {
    if (!pos || cells.has(cellKey(pos)) || (calibration && calibration !== pos.calibration_id)) return false
    calibration = pos.calibration_id
    cells.set(cellKey(pos), id)
    return true
  }
  for (const unit of roster.units) {
    const pos = boardPosition(unit.position)
    const id = observed(unit.identity)?.id
    if (observed(unit.kind) !== "champion" || typeof id !== "string" || !id || !add(pos, id)) return null
    if (!positions.has(id)) positions.set(id, [])
    positions.get(id).push(pos)
  }
  for (const reading of record.empty_cells) {
    if (!add(boardPosition(reading), null)) return null
  }
  const complete = roster.enumeration === "complete"
  if (complete && cells.size !== 28) return null
  return { owner: record.owner, calibration, complete, cells, positions }
}

function agreesWith(partial, full) {
  return partial.calibration === full.calibration &&
    [...partial.cells].every(([key, value]) => full.cells.has(key) && full.cells.get(key) === value)
}

function confirmedMoves(before, after, at) {
  if (!before || before.board.calibration !== after.calibration) return []
  const moves = []
  for (const [id, [from, duplicate]] of before.board.positions) {
    const [to, other] = after.positions.get(id) ?? []
    if (!to || duplicate || other || cellKey(from) === cellKey(to) ||
        before.board.cells.get(cellKey(to)) !== null || after.cells.get(cellKey(from)) !== null) continue
    moves.push({ owner: after.owner, id, from, to, beforeAt: before.at, afterAt: at })
  }
  return moves
}

export class ScoutBoardCache {
  constructor({ maxScoutAgeMs = 12000, selfId = "self" } = {}) {
    if (!Number.isFinite(maxScoutAgeMs) || maxScoutAgeMs <= 0) throw Error("invalid scout age")
    this.maxScoutAgeMs = maxScoutAgeMs
    this.selfId = selfId
    this.latestPts = -Infinity
    this.boards = new Map()
    this.self = null
    this.selected = null
    this.scope = null
  }

  observe({ frame, pts, timeBase, mediaTimeMs, context, boardObservation: record }) {
    const moves = []
    if (!Number.isSafeInteger(pts) || pts <= this.latestPts || !Number.isFinite(mediaTimeMs)) {
      return { moves, reason: "board_out_of_order" }
    }
    this.latestPts = pts
    this.self = null
    if (context?.phase === "combat" || context?.evidence?.includes("combat")) {
      this.boards.clear()
      this.selected = null
      return { moves, reason: "board_context_closed" }
    }
    const scout = context?.view === "scouting" && (["unknown", "planning"].includes(context.phase) ||
      (context.phase === "transition" && record?.confirmedScoutCamera === true))
    const home = context?.eligible === true && context.view === "self" && context.phase === "planning"
    if (!scout && !home) {
      if (context?.view === "scouting") this.selected = null
      return { moves, reason: "board_context_closed" }
    }
    const board = record && normalizeBoard(record, scout ? "scouting" : "self")
    if (!board || !record.matchId || !Number.isInteger(record.stage) || record.stage < 1 ||
        !Number.isInteger(record.round) || record.round < 1 || record.round > 7 ||
        (scout ? board.owner === this.selfId : board.owner !== this.selfId)) {
      if (scout) this.selected = null
      return { moves, reason: record?.reason ?? "board_unverified" }
    }

    const scope = JSON.stringify([record.matchId, record.stage, record.round])
    if (scope !== this.scope) {
      this.boards.clear()
      this.selected = null
      this.scope = scope
    }
    const at = { frame, pts, timeBase, mediaTimeMs }
    if (home) {
      this.self = { board, at, stage: record.stage, round: record.round }
      return { moves, reason: "self_board_observed" }
    }

    const cached = this.boards.get(board.owner)
    const previous = cached && mediaTimeMs - cached.at.mediaTimeMs <= this.maxScoutAgeMs ? cached : null
    if (!board.complete) {
      if (!previous || !agreesWith(board, previous.board)) this.boards.delete(board.owner)
      this.selected = null
      return { moves, reason: "opponent_board_partial" }
    }

    const unchanged = previous && agreesWith(board, previous.board)
    const changes = unchanged ? moves : confirmedMoves(previous, board, at)
    this.boards.set(board.owner, { board, at })
    if (changes.length) {
      this.selected = { owner: board.owner, moves: changes, expiresAt: mediaTimeMs + this.maxScoutAgeMs }
    } else if (!unchanged || this.selected?.owner !== board.owner) {
      this.selected = null
    }
    return { moves: changes, reason: changes.length ? "opponent_move_confirmed" : unchanged
      ? "opponent_board_unchanged" : "opponent_board_baseline" }
  }
}

export function scoutPosition(cache, { unitId, opponentUnitId }, mediaTimeMs, maxAgeMs) {
  const fail = reason => ({ reason })
  const { selected, self } = cache
  if (!selected) return fail("scout_move_missing")
  if (mediaTimeMs >= selected.expiresAt) return fail("scout_move_expired")
  if (!self || mediaTimeMs - self.at.mediaTimeMs >= maxAgeMs) return fail("self_board_unavailable")
  const move = selected.moves.find(item => item.id === opponentUnitId && item.from.col !== item.to.col && item.to.row < 2)
  if (!move) return fail("scouted_lane_change_unavailable")
  const [from, duplicate] = self.board.positions.get(unitId) ?? []
  if (!from || duplicate || from.row !== 3) return fail("self_unit_unconfirmed")
  const direction = Math.sign(6 - move.to.col - from.col)
  if (!direction) return fail("already_in_scouted_lane")
  const to = { ...from, col: from.col + direction }
  if (self.board.cells.get(cellKey(to)) !== null) return fail("destination_unconfirmed_empty")
  const key = JSON.stringify([move.afterAt.pts, move.owner, unitId, from.row, from.col, to.col])
  return { key, move, from, to, reason: "align_frontliner_with_scouted_backline" }
}
