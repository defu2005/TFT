// Review one requested placement using only observations tied to the selected frame.
const abstain = reason => ({ type: "abstain", reason })
const id = value => typeof value === "string" && value.trim().length > 0
const within = (value, max) => Number.isInteger(value) && value >= 0 && value <= max
const boardTile = position => position?.zone === "board" && within(position.row, 3) && within(position.col, 6)

export function reviewBenchPlacement(input, review) {
  if (input?.schema_version !== "tft.vod.input.v1" || !["vod", "synthetic"].includes(input.data_kind) ||
      !id(review?.snapshotId) || !id(review.trackId) || !id(review.unitId) || !within(review.benchSlot, 8)) {
    return abstain("placement_review_missing")
  }
  const snapshots = (input.snapshots ?? []).filter(snapshot => snapshot.id === review.snapshotId)
  const snapshot = snapshots[0]
  const at = snapshot?.at
  const { core, frame_count: frameCount, first_pts: firstPts } = input.source ?? {}
  if (snapshots.length !== 1 || !Number.isInteger(frameCount) || !within(at?.frame, frameCount - 1) ||
      !Number.isSafeInteger(at.pts) || !Number.isSafeInteger(firstPts) || at.pts < firstPts ||
      !Number.isInteger(core?.start_frame) || !Number.isInteger(core.end_frame_exclusive) ||
      at.frame < core.start_frame || at.frame >= core.end_frame_exclusive) return abstain("snapshot_unconfirmed")
  if (!Array.isArray(input.evidence) || input.evidence.some(item => !id(item?.id))) return abstain("evidence_unconfirmed")
  const evidence = new Map(input.evidence.map(item => [item.id, item]))
  if (evidence.size !== input.evidence.length) return abstain("evidence_unconfirmed")

  const proof = new Set()
  function read(reading) {
    if (reading?.status !== "observed" || reading.value == null || !Array.isArray(reading.evidence_ids)) return null
    const witnesses = reading.evidence_ids.filter(id => {
      const image = evidence.get(id)
      return image?.kind === "frame" && image.at?.frame === at.frame && image.at?.pts === at.pts
    })
    if (!witnesses.length) return null
    for (const id of witnesses) proof.add(id)
    return reading.value
  }
  if (read(snapshot.view) !== "self" || read(snapshot.phase) !== "planning") return abstain("not_self_planning")

  const owner = input.match?.pov_player_id
  const bench = read(snapshot.self?.bench)
  const board = read(snapshot.self?.board)
  if (!id(owner) || ![bench, board].every(roster => read(roster?.owner_id) === owner &&
      Array.isArray(roster?.units) && ["partial", "complete"].includes(roster.enumeration))) {
    return abstain("self_rosters_unconfirmed")
  }
  const selected = bench.units.filter(unit => unit?.track_id === review.trackId)
  const from = read(selected[0]?.position)
  if (selected.length !== 1 || from?.zone !== "bench" || from.slot !== review.benchSlot ||
      read(selected[0].kind) !== "champion" || read(selected[0].identity)?.id !== review.unitId ||
      bench.units.some(unit => unit !== selected[0] && read(unit?.position)?.slot === from.slot)) {
    return abstain("reviewed_unit_mismatch")
  }

  const capacity = read(review.capacity)
  if (!within(capacity?.used, 28) || !within(capacity?.limit, 28) || capacity.used >= capacity.limit) {
    return abstain("board_capacity_unconfirmed")
  }
  const to = read(review.emptyTarget)
  if (!boardTile(to)) return abstain("destination_unobserved")
  for (const unit of board.units) {
    const position = read(unit?.position)
    if (unit?.track_id === review.trackId ||
        boardTile(position) && position.row === to.row && position.col === to.col) {
      return abstain("board_evidence_conflict")
    }
  }

  return { type: "candidate", action: "bench_to_board", at, snapshotId: snapshot.id, trackId: review.trackId,
    unitId: review.unitId, from, to, evidenceIds: [...proof] }
}
