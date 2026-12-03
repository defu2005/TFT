// Score pilot JSONL against frozen owner-view labels.
import { readFileSync } from "node:fs"
import { pathToFileURL } from "node:url"

const valid = (value, max) => Number.isInteger(value) && value >= 0 && value <= max
const inside = (frame, [start, end]) => start <= frame && frame < end
const equalTile = (a, b) => a?.row === b.row && a?.col === b.col
const clock = ({ timeBase }) => timeBase?.join("/")
const home = row => row?.view === "self" && row.phase === "planning" && row.eligible === true

function checkTile(row, col) {
  if (!valid(row, 3) || !valid(col, 6)) throw new Error("Invalid board tile")
}

export function ownerToPilot(row, col) {
  checkTile(row, col)
  return { row: 3 - row, col }
}

export function profileToOwner(row, col, orientation) {
  checkTile(row, col)
  if (orientation === "rot180") return { row: 3 - row, col: 6 - col }
  if (orientation === "normal") return { row, col }
  throw new Error("Invalid profile orientation")
}

export function verifiedImageLabels(frame) {
  return (frame.units ?? []).filter(unit =>
    unit.zone === "board" && unit.identity_status === "observed" && unit.champion
  ).map(unit => ({ id: unit.champion, ...ownerToPilot(unit.row, unit.col) }))
}

export function verifyVisualMove(reference, labels) {
  const before = labels.get(reference.last_old_frame)
  const after = labels.get(reference.first_new_frame)
  const from = ownerToPilot(reference.from.row, reference.from.col)
  const to = ownerToPilot(reference.to.row, reference.to.col)
  const hasUnit = (label, tile) => verifiedImageLabels(label).filter(unit => unit.id === reference.id).length === 1 &&
    verifiedImageLabels(label).some(unit => unit.id === reference.id && equalTile(unit, tile))
  const isEmpty = (label, raw) => label.empty_cells?.some(tile => equalTile(tile, raw))
  if (!before || !after || before.frame >= after.frame || before.pts >= after.pts ||
      before.opponent !== reference.owner || after.opponent !== reference.owner ||
      before.view !== "scout" || after.view !== "scout" || before.round !== after.round ||
      before.phase !== "planning" || after.phase !== "planning" || equalTile(from, to) ||
      !hasUnit(before, from) || !hasUnit(after, to) ||
      !isEmpty(before, reference.to) || !isEmpty(after, reference.from)) {
    throw new Error("Frozen visual move lacks a consistent owner, champion, time, position, or vacancy")
  }
  return { owner: reference.owner, champion: reference.id, from, to, round: before.round,
    before: { frame: before.frame, pts: before.pts }, after: { frame: after.frame, pts: after.pts },
    guard28: reference.guard_28 }
}

function verifyBenchPlacement(reference, owner, labels) {
  const before = labels.get(reference.before_frame)
  const after = labels.get(reference.after_frame)
  const { from, to, champion } = reference
  const occupants = (frame, zone, at) => (frame.units ?? []).filter(unit => unit.zone === zone && at(unit))
  const benchSlot = unit => unit.bench_slot === from.slot
  const boardTile = unit => equalTile(unit, to)
  const witnessed = units => units.length === 1 &&
    units[0].identity_status === "observed" && units[0].champion === champion
  if (!before || !after || !owner || !champion || reference.kind !== "bench_to_board" ||
      from.zone !== "bench" || !valid(from.slot, 8) || to.zone !== "board" ||
      before.frame >= after.frame || before.pts >= after.pts || before.round !== after.round ||
      [before, after].some(label => label.opponent !== owner || label.view !== "scout" || label.phase !== "planning") ||
      !reference.destination_empty_before || !reference.source_empty_after ||
      !witnessed(occupants(before, "bench", benchSlot)) || !witnessed(occupants(after, "board", boardTile)) ||
      occupants(before, "board", boardTile).length || occupants(after, "bench", benchSlot).length ||
      !before.empty_cells?.some(boardTile) || !after.empty_bench_slots?.includes(from.slot)) {
    throw new Error("Frozen bench placement lacks consistent owner, champion, time, or vacancy evidence")
  }
  return { kind: reference.kind, owner, champion, round: before.round, from,
    to: { zone: "board", ...ownerToPilot(to.row, to.col) },
    before: { frame: before.frame, pts: before.pts }, after: { frame: after.frame, pts: after.pts } }
}

const observed = reading => reading?.status === "observed" && reading.evidence_ids?.length
  ? reading.value : null

function inspectBoard(label, sample) {
  const expected = verifiedImageLabels(label ?? {})
  if (!expected.length) return { expected: 0, matched: 0, owner: null }
  const record = sample.boardObservation
  const roster = observed(record?.opponent_board)
  const owner = record?.owner === label.opponent && observed(roster?.owner_id) === label.opponent
  const matched = owner ? expected.filter(tile => roster.units.some(unit =>
    observed(unit.identity)?.id === tile.id && equalTile(observed(unit.position), tile)
  )).length : 0
  return { expected: expected.length, matched, owner }
}

function completeRoster(sample, owner) {
  const record = sample?.boardObservation
  const roster = observed(record?.opponent_board)
  if (record?.owner !== owner || observed(roster?.owner_id) !== owner ||
      roster?.enumeration !== "complete" || !Array.isArray(roster.units) ||
      !Array.isArray(record.empty_cells)) return null
  const cells = new Map()
  function add(tile, id) {
    if (tile?.zone !== "board" || !valid(tile.row, 3) || !valid(tile.col, 6)) return false
    const key = tile.row * 7 + tile.col
    if (cells.has(key)) return false
    cells.set(key, id)
    return true
  }
  for (const unit of roster.units) {
    const id = observed(unit.identity)?.id
    if (!id || !add(observed(unit.position), id)) return null
  }
  for (const empty of record.empty_cells) {
    if (!add(observed(empty), null)) return null
  }
  return cells.size === 28 ? cells : null
}

function confirmsMove(before, after, move) {
  const old = completeRoster(before, move.owner)
  const next = completeRoster(after, move.owner)
  if (!old || !next) return false
  const key = ({ row, col }) => row * 7 + col
  return [...old.values()].filter(id => id === move.id).length === 1 &&
    [...next.values()].filter(id => id === move.id).length === 1 &&
    old.get(key(move.from)) === move.id && next.get(key(move.to)) === move.id &&
    old.get(key(move.to)) === null && next.get(key(move.from)) === null
}

function confirmsPosition(row, reference, boards, contexts) {
  const from = ownerToPilot(reference.from.row, reference.from.col)
  const to = ownerToPilot(reference.to.row, reference.to.col)
  const evidence = boards.get(row.selfBoardAt?.frame)
  if (row.unitId !== reference.unit || row.condition !== reference.condition ||
      row.from?.zone !== "board" || row.to?.zone !== "board" ||
      !equalTile(row.from, from) || !equalTile(row.to, to) || !evidence ||
      row.selfBoardAt.pts !== evidence.pts || clock(row.selfBoardAt) !== clock(evidence) ||
      evidence.frame <= row.scoutEvidence?.afterAt?.frame ||
      evidence.mediaTimeMs > row.emittedAtMediaMs || !home(contexts.get(evidence.frame))) return false
  const record = evidence.boardObservation
  const roster = observed(record?.self?.board)
  if (record?.owner !== "self" || observed(roster?.owner_id) !== "self" ||
      !Array.isArray(roster?.units) || !Array.isArray(record.empty_cells)) return false
  const units = roster.units.filter(unit => observed(unit.identity)?.id === reference.unit)
  const onTile = (reading, tile) => {
    const position = observed(reading)
    return position?.zone === "board" && equalTile(position, tile)
  }
  return units.length === 1 && onTile(units[0].position, from) &&
    record.empty_cells.some(cell => onTile(cell, to)) && !roster.units.some(unit => onTile(unit.position, to))
}

function sameMove(a, b) {
  return a?.owner === b.owner && a.id === b.id && equalTile(a.from, b.from) && equalTile(a.to, b.to) &&
    a.beforeAt?.frame === b.beforeAt.frame && a.beforeAt.pts === b.beforeAt.pts &&
    a.afterAt?.frame === b.afterAt.frame && a.afterAt.pts === b.afterAt.pts
}

function validateClock(timeline, anchors, source) {
  const frames = new Map()
  const [num, den] = source.time_base.split("/").map(Number)
  let lastPts = -Infinity
  for (const row of timeline) {
    if (frames.has(row.frame) || !valid(row.frame, source.frame_count - 1) ||
        !Number.isSafeInteger(row.pts) || row.pts <= lastPts ||
        clock(row) !== source.time_base ||
        Math.abs(row.mediaTimeMs - (row.pts - source.first_pts) * num * 1000 / den) > .05 ||
        !Number.isFinite(row.mediaTimeMs) ||
        (anchors.has(row.frame) && anchors.get(row.frame).pts !== row.pts)) {
      throw new Error(`Frame ${row.frame}: PTS, time base or media clock mismatch`)
    }
    frames.set(row.frame, row)
    lastPts = row.pts
  }
  return frames
}

function contextAtTime(sorted, time) {
  let low = 0
  let high = sorted.length
  while (low < high) {
    const middle = (low + high) >> 1
    if (sorted[middle].mediaTimeMs <= time + .001) low = middle + 1
    else high = middle
  }
  return sorted[low - 1]
}

export function score(manifest, trace) {
  const labels = new Map(manifest.frames.map(label => [label.frame, label]))
  const sorted = type => trace.filter(x => x.type === type).sort((a, b) => a.frame - b.frame)
  const traceSource = trace.find(row => row.type === "validationSource")
  const traceKind = traceSource?.kind ?? "runtime"
  if (!["runtime", "synthetic", "manual-labels"].includes(traceKind) ||
      (traceSource?.mediaSha256 && traceSource.mediaSha256 !== manifest.source.media_sha256)) {
    throw new Error("Trace source does not match the manifest")
  }
  const timeline = sorted("contextObservation")
  const contexts = validateClock(timeline, labels, manifest.source)
  const boards = validateClock(sorted("boardObservation"), labels, manifest.source)
  const changes = sorted("scoutMove").flatMap(row => {
    if (!row.moves?.length) throw new Error(`Empty scoutMove at frame ${row.frame}`)
    return row.moves.map(move => {
      const before = boards.get(move.beforeAt?.frame)
      const after = boards.get(move.afterAt?.frame)
      if (!before || !after || before.frame >= after.frame || after.frame !== row.frame ||
          row.pts !== after.pts || move.beforeAt.pts !== before.pts || move.afterAt.pts !== after.pts ||
          clock(move.beforeAt) !== manifest.source.time_base || clock(move.afterAt) !== manifest.source.time_base) {
        throw new Error(`scoutMove at frame ${row.frame}: PTS does not match its board observations`)
      }
      return { frame: row.frame, move }
    })
  })
  const positions = trace.filter(row => row.type === "suggestion" && row.action === "position")
    .map(row => {
      const when = contextAtTime(timeline, row.emittedAtMediaMs)
      return { row, when, frame: when?.frame ?? row.contextAt?.frame ?? row.at?.frame }
    })
  const cases = manifest.cases.map(item => {
    const required = [...new Set([...item.evidence_frames, ...item.self_frames,
      ...item.scout_intervals.flat(), ...(item.suggestion_window ?? [])])]
    const scoutWindows = item.scout_intervals
    const positionWindows = [...scoutWindows, ...(item.suggestion_window ? [item.suggestion_window] : [])]
    for (let i = 0; i < item.self_frames.length; i += 2) {
      positionWindows.push([item.self_frames[i], (item.self_frames[i + 1] ?? item.self_frames[i]) + 1])
    }
    const requiredSet = new Set(required)
    if (traceKind === "runtime") {
      for (const [start, stop] of positionWindows) {
        for (let frame = start; frame < stop; frame++) requiredSet.add(frame)
      }
    }
    const missing = [...requiredSet].filter(n => !boards.has(n) || !contexts.has(n))
    const inWindows = (entry, ranges) => ranges.some(range => inside(entry.frame, range))
    const localChanges = changes.filter(entry => inWindows(entry, scoutWindows))
    const localPositions = positions.filter(entry => inWindows(entry, positionWindows) ||
      inWindows({ frame: entry.row.scoutEvidence?.afterAt?.frame }, scoutWindows))
    const visualMove = item.move?.last_old_frame != null ? verifyVisualMove(item.move, labels) : undefined
    const visualPlacement = item.observed_placement
      ? verifyBenchPlacement(item.observed_placement, item.opponent, labels) : undefined
    const expected = item.move?.guard_28 === false ? 0 : item.expected_position_delta ?? 0
    const expectedPositions = item.move?.guard_28 === false ? 0 : item.expected_new_position_suggestions
    const problems = []
    if (localChanges.length > expected || (!missing.length && localChanges.length < expected)) problems.push(`wanted ${expected} moves, got ${localChanges.length}`)
    if (localPositions.length > expectedPositions || (!missing.length && localPositions.length < expectedPositions)) {
      problems.push(`wanted ${expectedPositions} position suggestions, got ${localPositions.length}`)
    }
    if (item.move && expected === 1 && localChanges.length === 1) {
      const { move } = localChanges[0]
      const reference = item.move
      if (move.owner !== reference.owner || move.id !== reference.id ||
          !equalTile(move.from, ownerToPilot(reference.from.row, reference.from.col)) ||
          !equalTile(move.to, ownerToPilot(reference.to.row, reference.to.col)) ||
          !inside(move.beforeAt.frame, reference.before_frames) ||
          !inside(move.afterAt.frame, reference.after_frames)) problems.push("move differs from the frozen pair")
      if (!confirmsMove(boards.get(move.beforeAt.frame), boards.get(move.afterAt.frame), move)) {
        problems.push("two complete rosters must confirm a unique unit and both vacant endpoints")
      }
    }
    for (const { row, when } of localPositions) {
      if (!home(when) || !home(row.contextAt) || row.contextAt.pts !== contexts.get(row.contextAt.frame)?.pts ||
          !item.suggestion_window || !inside(when.frame, item.suggestion_window) ||
          localChanges.length !== 1 || row.opponentId !== localChanges[0].move.owner ||
          !sameMove(row.scoutEvidence, localChanges[0].move) ||
          !Number.isFinite(row.emittedAtMediaMs) ||
          row.emittedAtMediaMs < boards.get(localChanges[0].frame).mediaTimeMs) {
        problems.push("position suggestion has wrong timing, context, or scout evidence")
      }
      if (item.position && !confirmsPosition(row, item.position, boards, contexts)) {
        problems.push("position suggestion differs from the frozen self unit, destination, or vacancy evidence")
      }
    }
    const labelled = item.evidence_frames.filter(n => boards.has(n)).map(n => ({
      frame: n, ...inspectBoard(labels.get(n), boards.get(n)),
    })).filter(row => row.expected > 0)
    const mismatches = labelled.filter(row => row.matched < row.expected)
    for (const frame of item.evidence_frames) {
      const covered = labels.get(frame)?.units?.filter(unit => unit.zone === "board" && unit.identity_status === "obscured")
      const empty = boards.get(frame)?.boardObservation?.empty_cells ?? []
      if (covered?.some(unit => empty.some(cell => equalTile(observed(cell), ownerToPilot(unit.row, unit.col))))) {
        problems.push(`frame ${frame}: an obscured occupied tile was reported empty`)
      }
    }
    return {
      id: item.id, status: problems.length ? "fail" : missing.length ? "unscored" : "pass",
      moves: localChanges.length, positionSuggestions: localPositions.length, visualMove, visualPlacement,
      boardLabels: labelled, unmatchedBoardFrames: mismatches.map(row => row.frame),
      missingFrames: missing.length, firstMissingFrames: missing.slice(0, 12), problems, scoutWindows, positionWindows,
    }
  })
  const outside = (entry, field) => !cases.some(item => item[field].some(range => inside(entry.frame, range)))
  return { traceKind, cases, outsideCaseMoves: changes.filter(entry => outside(entry, "scoutWindows")).length,
    outsideCasePositions: positions.filter(entry => outside(entry, "positionWindows") &&
      outside({ frame: entry.row.scoutEvidence?.afterAt?.frame }, "scoutWindows")).length }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [, , manifestPath, tracePath] = process.argv
  if (!manifestPath || !tracePath) {
    console.error("Usage: node score.mjs MANIFEST.json PILOT-TRACE.jsonl")
    process.exit(2)
  }
  try {
    const manifest = JSON.parse(readFileSync(manifestPath, "utf8"))
    const trace = readFileSync(tracePath, "utf8").split(/\r?\n/).filter(line => line.trim()).map(line => JSON.parse(line))
    const result = score(manifest, trace)
    console.log(JSON.stringify(result, null, 2))
    if (result.cases.some(item => item.status !== "pass" || item.unmatchedBoardFrames.length)) process.exitCode = 1
  } catch (error) {
    console.error(error.message)
    process.exitCode = 1
  }
}
