import { isFrameEvidenceAt } from "../data/vodFrame.js"

const swordName = "B.F. Sword"
const deathblade = { id: null, display_name: "Deathblade" }
const abstain = reason => ({ type: "abstain", reason })
const text = value => typeof value === "string" && value.trim().length > 0
const index = (value, max = Number.MAX_SAFE_INTEGER) => Number.isSafeInteger(value) && value >= 0 && value <= max

// Review a requested item placement using the case verified in Set 19 patch 19.1.
export function reviewItemPlacement(input, review) {
  if (input?.schema_version !== "tft.vod.input.v1" || !["vod", "synthetic"].includes(input.data_kind) ||
      !text(review?.snapshotId) || !text(review.trackId) || !index(review.inventorySlot)) {
    return abstain("item_review_missing")
  }
  const snapshots = Array.isArray(input.snapshots) ? input.snapshots.filter(snapshot => snapshot?.id === review.snapshotId) : []
  const snapshot = snapshots[0]
  const at = snapshot?.at
  const { core, frame_count: frameCount, first_pts: firstPts } = input.source ?? {}
  if (snapshots.length !== 1 || !index(frameCount) || !index(at?.frame, frameCount - 1) ||
      !Number.isSafeInteger(at.pts) || !Number.isSafeInteger(firstPts) || at.pts < firstPts ||
      !index(core?.start_frame) || !index(core?.end_frame_exclusive, frameCount) ||
      at.frame < core.start_frame || at.frame >= core.end_frame_exclusive) return abstain("snapshot_unconfirmed")

  if (!Array.isArray(input.evidence) || input.evidence.some(entry => !text(entry?.id))) {
    return abstain("evidence_unconfirmed")
  }
  const evidence = new Map(input.evidence.map(entry => [entry.id, entry]))
  if (evidence.size !== input.evidence.length) return abstain("evidence_unconfirmed")

  const proof = new Set()
  const available = entry => entry && (!entry.at || entry.at.frame <= at.frame && entry.at.pts <= at.pts)
  function read(reading) {
    if (reading?.status !== "observed" || reading.value == null || !Array.isArray(reading.evidence_ids)) return null
    const referenced = reading.evidence_ids.map(id => evidence.get(id))
    if (!referenced.every(available)) return null
    const witnesses = referenced.filter(entry => isFrameEvidenceAt(entry, at))
    if (!witnesses.length) return null
    for (const entry of witnesses) proof.add(entry.id)
    return reading.value
  }

  const { set, patch, pov_player_id: owner } = input.match ?? {}
  if (set?.value !== "19" || patch?.value !== "19.1" ||
      ![set, patch].every(reading => ["observed", "inferred"].includes(reading.status) &&
        Array.isArray(reading.evidence_ids) && reading.evidence_ids.length &&
        reading.evidence_ids.every(id => available(evidence.get(id))))) {
    return abstain("unsupported_item_rules")
  }
  if (read(snapshot.view) !== "self" || read(snapshot.phase) !== "planning") return abstain("not_self_planning")

  const inventory = read(snapshot.self?.item_inventory)
  const item = ["partial", "complete"].includes(inventory?.enumeration) &&
    read(inventory.occupied_slots?.[review.inventorySlot])
  if (item?.display_name !== swordName) return abstain("source_item_unconfirmed")

  const board = read(snapshot.self?.board)
  if (!text(owner) || read(board?.owner_id) !== owner || !Array.isArray(board?.units) ||
      !["partial", "complete"].includes(board.enumeration)) return abstain("target_unconfirmed")
  const targets = board.units.filter(unit => unit?.track_id === review.trackId)
  const unit = targets[0]
  const identity = read(unit?.identity)
  const to = read(unit?.position)
  if (targets.length !== 1 || read(unit.kind) !== "champion" || !(text(identity?.id) || text(identity?.display_name)) ||
      to?.zone !== "board" || !index(to.row, 3) || !index(to.col, 6) || !text(to.calibration_id)) {
    return abstain("target_unconfirmed")
  }
  if ((identity.id != null && identity.id !== "vayne") ||
      (identity.display_name != null && identity.display_name !== "Vayne")) return abstain("unsupported_item_target")
  if (board.units.some(other => {
    if (other === unit) return false
    const position = read(other?.position)
    return position?.zone === "board" && position.row === to.row && position.col === to.col
  })) return abstain("target_conflict")

  const equipped = read(unit.items)
  if (!Array.isArray(equipped)) return abstain("target_items_unconfirmed")
  const craft = equipped.length === 1 && read(equipped[0])?.display_name === swordName
  if (equipped.length && !craft) return abstain("unsupported_item_placement")

  return { type: "candidate", action: craft ? "craft" : "equip", at, snapshotId: snapshot.id,
    inventorySlot: review.inventorySlot, item, trackId: review.trackId, unit: identity, to,
    result: craft ? { ...deathblade } : item, evidenceIds: [...proof] }
}
