import { createHash } from "node:crypto"
import { lstatSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { replayHudEvidence } from "./hudEvidence.js"
import { validateObservationDelta } from "./observations.js"

const supportedFields = new Set(["gold", "level", "stage", "xp"])
const collectorFields = new Set([...supportedFields, "streak", "timer"])
const maxInputBytes = 8 * 1024 * 1024

function requireArchive(condition, message) {
  if (!condition) throw new Error("HUD archive alignment: " + message)
}

function readLocal(path) {
  const file = lstatSync(path)
  requireArchive(file.isFile() && file.size <= maxInputBytes, "expected a bounded local artifact")
  const bytes = readFileSync(path)
  requireArchive(bytes.length <= maxInputBytes, "artifact exceeded size limit")
  return bytes
}

function artifact(directory, entry) {
  requireArchive(entry && typeof entry.file === "string" && /^[A-Za-z0-9][A-Za-z0-9._-]{0,254}$/.test(entry.file),
    "artifact must use a local filename")
  const file = join(directory, entry.file)
  const bytes = readLocal(file)
  const hash = createHash("sha256").update(bytes).digest("hex")
  requireArchive(hash === entry.sha256, "checksum mismatch for " + entry.file)
  return {file, bytes, hash}
}

function field(value) {
  return {status: value === null ? "unknown" : "observed", value}
}

function eventFields(name, value) {
  if (name === "stage") {
    if (value === null) return {stage: field(null), round: field(null)}
    requireArchive(typeof value === "string" && /^[1-9]\d*-[1-9]\d*$/.test(value), "invalid stage token")
    const [stage, round] = value.split("-").map(Number)
    return {stage: field(stage), round: field(round)}
  }
  if (name === "xp" && value !== null) {
    requireArchive(Array.isArray(value) && value.length === 2, "invalid XP pair")
    return {xp: field({current: value[0], needed: value[1]})}
  }
  return {[name]: field(value)}
}

function clipTime(seconds, clipLength) {
  const deciseconds = seconds * 10
  const timeMs = Math.round(deciseconds) * 100
  requireArchive(typeof seconds === "number" && Math.abs(deciseconds - Math.round(deciseconds)) < 1e-6 &&
    Number.isSafeInteger(timeMs) && timeMs >= 0 && timeMs <= clipLength, "invalid clip timestamp")
  return timeMs
}

function delta(first, timeMs, sequence, source, fields) {
  return validateObservationDelta({
    schema: "tft.observation.delta.v1", matchId: first.matchId, timeBasis: "match", timeMs, sequence,
    label: first.label, set: first.set, patch: null, source, fields,
  })
}

function niftyRecords(context, logged, source) {
  const {first, clipLength} = context
  const records = []
  let lastTime = -1
  let revision
  let confirmations
  let schemaVersion
  const fieldsAtTime = new Set()
  let accepted = 0
  let skipped = 0
  for (const [lineIndex, line] of logged.bytes.toString("utf8").split(/\r?\n/).entries()) {
    if (!line.trim()) continue
    const row = JSON.parse(line)
    const timeMs = clipTime(row?.t_file_s, clipLength)
    requireArchive([1, 2].includes(row?.schemaVersion) && row.src === "ocr" && row.source === source &&
      typeof row.reader_commit === "string" && /^[a-f0-9]{7,40}$/.test(row.reader_commit) &&
      Number.isSafeInteger(row.k) && row.k >= 1 &&
      timeMs >= lastTime &&
      collectorFields.has(row.field) && Object.hasOwn(row, "value"), "invalid Nifty event at line " + (lineIndex + 1))
    if (timeMs !== lastTime) fieldsAtTime.clear()
    requireArchive(!fieldsAtTime.has(row.field), "duplicate Nifty field at one media timestamp")
    fieldsAtTime.add(row.field)
    lastTime = timeMs
    revision ??= row.reader_commit
    confirmations ??= row.k
    schemaVersion ??= row.schemaVersion
    requireArchive(row.reader_commit === revision && row.k === confirmations && row.schemaVersion === schemaVersion,
      "Nifty collector changed configuration within the clip")
    if (!supportedFields.has(row.field)) {
      skipped++
      continue
    }
    const provenance = {kind: "screen", streamId: "nifty-collector",
      version: "nifty-collector-v" + schemaVersion + "-" + revision,
      evidenceId: "sha256:" + logged.hash + ":" + (lineIndex + 1)}
    records.push(delta(first, timeMs, lineIndex, provenance, eventFields(row.field, row.value)))
    accepted++
  }
  requireArchive(accepted > 0, "no supported Nifty events")
  return {records, accepted, skipped}
}

function manualHpRecords(context, logged, version) {
  requireArchive(typeof version === "string" && /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(version),
    "manual HP requires a source version")
  const {first, clipLength} = context
  const records = []
  const counts = {observed: 0, estimated: 0, conflict: 0, unknown: 0}
  let lastTime = -1
  for (const [lineIndex, line] of logged.bytes.toString("utf8").split(/\r?\n/).entries()) {
    if (!line.trim()) continue
    const row = JSON.parse(line)
    const timeMs = clipTime(row?.t_file_s, clipLength)
    requireArchive(timeMs > lastTime && Object.hasOwn(row, "streamer_hp") && Object.hasOwn(row, "hp_rail") &&
      Object.hasOwn(row, "streamer_rail_row"), "invalid or unordered HP annotation")
    lastTime = timeMs
    const {streamer_hp: hp, hp_rail: rail, streamer_rail_row: position} = row
    const canCompare = Number.isInteger(position) && position >= 1 && position <= 8 &&
      Array.isArray(rail) && rail.length === 8 && Number.isInteger(rail[position - 1])
    const status = hp === null ? "unknown" : !canCompare ? "estimated" : hp === rail[position - 1] ? "observed" : "conflict"
    requireArchive(hp === null || (Number.isSafeInteger(hp) && hp >= 0 && hp <= 2147483647), "invalid HP value")
    counts[status]++
    records.push(delta(first, timeMs, lineIndex, {
      kind: "manual", streamId: "manual-hp-rail", version,
      evidenceId: "sha256:" + logged.hash + ":" + (lineIndex + 1),
    }, {hp: {status, value: status === "conflict" ? null : hp}}))
  }
  requireArchive(records.length > 0, "empty HP annotations")
  return {records, counts}
}

export function readAlignedHudArchive(indexPath) {
  const index = JSON.parse(readLocal(indexPath).toString("utf8"))
  const {vodId, sourceStartMs, sourceEndMs, nifty, manualHp, hud} = index ?? {}
  requireArchive(index?.schema === "tft.hud-archive-alignment.v1" && typeof vodId === "string" &&
    /^\d+$/.test(vodId) && Number.isSafeInteger(sourceStartMs) && sourceStartMs >= 0 &&
    sourceStartMs % 1000 === 0 && Number.isSafeInteger(sourceEndMs) && sourceEndMs > sourceStartMs &&
    typeof index.alignmentReference === "string" && index.alignmentReference.trim() && (nifty || manualHp),
  "expected a documented VOD clip interval and at least one supplementary stream")
  const directory = dirname(indexPath)
  const manifest = artifact(directory, hud)
  const archived = replayHudEvidence(manifest.file)
  requireArchive(createHash("sha256").update(readLocal(manifest.file)).digest("hex") === manifest.hash,
    "HUD manifest changed during replay")
  requireArchive(archived.label === "real" && archived.captureMode === "video" &&
    archived.mediaOriginMs === sourceStartMs && archived.frames.length > 0 &&
    archived.frames.every(frame => frame.timeMs >= sourceStartMs && frame.timeMs <= sourceEndMs),
  "sealed HUD archive does not match the documented clip interval")

  const first = archived.frames[0]
  const context = {first, clipLength: sourceEndMs - sourceStartMs}
  const streams = [archived.frames.map(frame => ({...frame, timeBasis: "match", timeMs: frame.timeMs - sourceStartMs}))]
  const files = new Set([manifest.file])
  const suffix = "-" + vodId + "-" + String(sourceStartMs / 1000).padStart(5, "0") + ".mp4"
  const audit = {vodId, sourceStartMs, sourceEndMs, alignmentReference: index.alignmentReference,
    niftyEvents: 0, outOfContractEvents: 0, hudFrames: archived.frames.length}
  for (const entry of [nifty, manualHp].filter(Boolean)) {
    requireArchive(typeof entry.source === "string" && entry.source.endsWith(suffix),
      "supplementary source filename does not match the documented VOD cut")
    const input = artifact(directory, entry)
    requireArchive(!files.has(input.file), "expected distinct artifacts")
    files.add(input.file)
    if (entry === nifty) {
      const {records, accepted, skipped} = niftyRecords(context, input, entry.source)
      streams.push(records)
      audit.niftyEvents = accepted
      audit.outOfContractEvents = skipped
    } else {
      const {records, counts} = manualHpRecords(context, input, entry.version)
      streams.push(records)
      audit.manualHp = counts
    }
  }
  requireArchive(new Set(streams.map(records => records[0].source.streamId)).size === streams.length,
    "stream IDs must be distinct")
  return {records: streams.flat(), audit}
}
