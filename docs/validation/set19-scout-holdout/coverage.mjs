// Report board coverage from frozen labels without inferring missing cell states.
import { readFileSync } from "node:fs"
import { pathToFileURL } from "node:url"
import { auditBoard } from "./board-audit.mjs"
import { ownerToPilot } from "./score.mjs"

const reasons = new Map([
  ["Quân nhỏ tím có đế đứng tại ô; danh tính chưa khóa.", "identity_unresolved"],
  ["Có chân quân ở tâm ô hoặc sát tâm; chưa khóa danh tính.", "identity_unresolved"],
  ["Có mô hình hoặc vũ khí chồng lên ô; chưa khóa được danh tính hoặc biên ô.", "model_or_boundary_ambiguous"],
  ["Có chân, bóng hoặc vũ khí quân. Danh tính hoặc ranh giới ô chưa được khóa.", "model_or_boundary_ambiguous"],
  ["Hiệu ứng xanh vị trí mép trái che chân và ranh giới hai hàng.", "effect_occlusion"],
  ["Vòng xanh, thân quân, hoặc thanh máu chồng lên tâm ô.", "mixed_occlusion"],
  ["Thanh máu và biểu tượng trang bị của Graves nằm sát tâm ô.", "ui_occlusion"],
  ["Mô hình hoặc thanh máu hàng chờ và hàng sau chồng lên ô.", "mixed_occlusion"],
  ["Vòng xanh còn ở ô nguồn, chưa xác nhận ô trống từ ảnh này.", "vacancy_unresolved"],
  ["Cổng sáng và chỉ số 0/4 đè phần ô giữa ảnh.", "mixed_occlusion"],
  ["Chưa khóa tâm ô và danh tính trên góc camera sân mình.", "self_view_uncalibrated"],
  ["Giao diện góc phải gần ô, chưa xác nhận biên sân.", "ui_occlusion"],
  ["Mô hình lớn phủ tâm ô và ranh giới giữa hai hàng.", "model_occlusion"],
  ["Chuyển cảnh sang round mới, các lớp hình chồng nhau.", "camera_transition"],
])

function unknownReason(cell, frame) {
  const reason = reasons.get(cell.evidence)
  if (!reason) throw new Error(`Frame ${frame}: unclassified unknown evidence at ${cell.row},${cell.col}`)
  return reason
}

export function cellCoverage(frame) {
  if (Object.hasOwn(frame, "unknown_cells") || frame.board_coverage === "complete") auditBoard(frame)
  const byCell = new Map()
  function add(cell, state, extra = {}) {
    const { row, col, evidence } = cell
    ownerToPilot(row, col)
    const key = row * 7 + col
    if (byCell.has(key)) throw new Error(`Frame ${frame.frame}: duplicate tile ${row},${col}`)
    if (!evidence?.trim()) throw new Error(`Frame ${frame.frame}: missing cell evidence at ${row},${col}`)
    byCell.set(key, { row, col, state, ...extra, evidence })
  }
  for (const unit of (frame.units ?? []).filter(unit => unit.zone === "board")) {
    if (unit.identity_status === "observed" && unit.champion?.trim()) {
      add(unit, "occupied", { champion: unit.champion })
    } else if (unit.identity_status === "obscured") {
      add(unit, "unknown", { reason: "identity_obscured" })
    } else {
      throw new Error(`Frame ${frame.frame}: unsupported board identity status`)
    }
  }
  for (const cell of frame.empty_cells ?? []) add(cell, "empty")
  for (const cell of frame.unknown_cells ?? []) {
    add(cell, "unknown", { reason: unknownReason(cell, frame.frame) })
  }
  const cells = Array.from({ length: 28 }, (_, i) => byCell.get(i) ?? {
    row: Math.floor(i / 7), col: i % 7, state: "unknown", reason: "unlabelled",
  })
  const unknownByReason = {}
  let known = 0
  for (const cell of cells) {
    if (cell.reason) unknownByReason[cell.reason] = (unknownByReason[cell.reason] ?? 0) + 1
    else known++
  }
  return { frame: frame.frame, pts: frame.pts, view: frame.view, owner: frame.opponent ?? null,
    known, unknown: 28 - known, unknownByReason, cells }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const manifest = JSON.parse(readFileSync(process.argv[2], "utf8"))
  const frames = manifest.frames.map(cellCoverage)
  if (new Set(frames.map(frame => frame.frame)).size !== frames.length) throw new Error("Duplicate evidence frame")
  console.log(JSON.stringify({ frames }, null, 2))
}
