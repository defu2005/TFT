// Exercise the pinned pilot cache with facts from manually labelled frames.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { pathToFileURL } from "node:url"
import { ownerToPilot, verifiedImageLabels } from "./score.mjs"

const [, , manifestPath, pilotPath] = process.argv
if (!manifestPath || !pilotPath) {
  console.error("Usage: node replay-labels.mjs MANIFEST.json PILOT-WORKTREE")
  process.exit(2)
}

const { ScoutBoardCache, scoutPosition } = await import(pathToFileURL(resolve(pilotPath, "src/replay/scoutBoard.js")))
const manifest = JSON.parse(readFileSync(manifestPath, "utf8"))
const timeBase = manifest.source.time_base.split("/").map(Number)
const cache = new ScoutBoardCache()
const calibration_id = "manual-owner-view"
const emit = row => process.stdout.write(JSON.stringify(row) + "\n")
emit({ type: "validationSource", kind: "manual-labels", vodId: manifest.source.vod_id,
  mediaSha256: manifest.source.media_sha256 })

for (const label of [...manifest.frames].sort((a, b) => a.frame - b.frame)) {
  const { frame, pts } = label
  const [stage, round] = label.round.split("-").map(Number)
  const mediaTimeMs = (pts - manifest.source.first_pts) * timeBase[0] * 1000 / timeBase[1]
  const at = { frame, pts, timeBase, mediaTimeMs }
  const view = { scout: "scouting", self: "self", unknown: "unknown" }[label.view]
  const eligible = view === "self" && label.phase === "planning" &&
    (label.self_confirmed === true || manifest.cases.some(item => item.self_frames.some(
      (number, index) => index % 2 === 1 && number === frame,
    )))
  const context = { view, phase: label.phase, eligible }
  const evidence_ids = [`manual-frame-${frame}`]
  const observed = value => ({ status: "observed", value, evidence_ids, reason: null })
  const position = tile => observed({ zone: "board", row: tile.row, col: tile.col, calibration_id })
  const units = verifiedImageLabels(label).map(tile => ({
    kind: observed("champion"), identity: observed({ id: tile.id }),
    position: position(tile),
  }))
  const empty_cells = (label.empty_cells ?? []).map(tile => position(ownerToPilot(tile.row, tile.col)))
  const enumeration = label.board_coverage === "complete" ? "complete" : "partial"
  const owner = label.opponent
  const boardObservation = view === "scouting" && owner && (units.length || empty_cells.length) ? {
    owner, stage, round, matchId: manifest.source.vod_id, empty_cells,
    opponent_board: observed({ owner_id: observed(owner), units, enumeration }),
  } : undefined
  const { reason, moves } = cache.observe({ ...at, context, boardObservation })
  emit({ type: "contextObservation", ...at, ...context })
  emit({ type: "boardObservation", ...at, reason, boardObservation })
  if (moves.length) emit({ type: "scoutMove", ...at, moves })
  if (eligible) {
    const candidate = scoutPosition(cache, { unitId: "galio", opponentUnitId: "varus" }, mediaTimeMs, 450)
    emit({ type: "positioningCheck", ...at, reason: candidate.reason })
  }
}
