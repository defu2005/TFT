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

export function readAlignedHudArchive(indexPath) {
  const index = JSON.parse(readLocal(indexPath).toString("utf8"))
  const {vodId, sourceStartMs, sourceEndMs, nifty, hud} = index ?? {}
  requireArchive(index?.schema === "tft.hud-archive-alignment.v1" && typeof vodId === "string" &&
    /^\d+$/.test(vodId) && Number.isSafeInteger(sourceStartMs) && sourceStartMs >= 0 &&
    sourceStartMs % 1000 === 0 && Number.isSafeInteger(sourceEndMs) && sourceEndMs > sourceStartMs &&
    typeof index.alignmentReference === "string" && index.alignmentReference.trim(),
  "expected a documented VOD clip interval")
  const directory = dirname(indexPath)
  const logged = artifact(directory, nifty)
  const manifest = artifact(directory, hud)
  requireArchive(logged.file !== manifest.file, "expected different OCR log and HUD manifest artifacts")
  const archived = replayHudEvidence(manifest.file)
  requireArchive(createHash("sha256").update(readLocal(manifest.file)).digest("hex") === manifest.hash,
    "HUD manifest changed during replay")
  const clipLength = sourceEndMs - sourceStartMs
  requireArchive(archived.label === "real" && archived.captureMode === "video" &&
    archived.mediaOriginMs === sourceStartMs && archived.frames.length > 0 &&
    archived.frames.every(frame => frame.timeMs >= sourceStartMs && frame.timeMs <= sourceEndMs),
  "sealed HUD archive does not match the documented clip interval")

  const clipSeconds = String(sourceStartMs / 1000).padStart(5, "0")
  const expectedSuffix = "-" + vodId + "-" + clipSeconds + ".mp4"
  requireArchive(typeof nifty.source === "string" && nifty.source.endsWith(expectedSuffix),
    "Nifty source filename does not match the documented VOD cut")
  const first = archived.frames[0]
  const streams = archived.frames.map(frame => ({...frame, timeBasis: "match", timeMs: frame.timeMs - sourceStartMs}))
  const streamId = "nifty-collector"
  requireArchive(first.source.streamId !== streamId, "stream IDs must be distinct")
  let lastTime = -1
  let revision
  let confirmations
  const fieldsAtTime = new Set()
  let accepted = 0
  let skipped = 0
  for (const [lineIndex, line] of logged.bytes.toString("utf8").split(/\r?\n/).entries()) {
    if (!line.trim()) continue
    const row = JSON.parse(line)
    const deciseconds = row?.t_file_s * 10
    const timeMs = Math.round(deciseconds) * 100
    requireArchive(row?.schemaVersion === 2 && row.src === "ocr" && row.source === nifty.source &&
      typeof row.reader_commit === "string" && /^[a-f0-9]{7,40}$/.test(row.reader_commit) &&
      Number.isSafeInteger(row.k) && row.k >= 1 &&
      typeof row.t_file_s === "number" && Math.abs(deciseconds - Math.round(deciseconds)) < 1e-6 &&
      Number.isSafeInteger(timeMs) && timeMs >= 0 && timeMs >= lastTime && timeMs <= clipLength &&
      collectorFields.has(row.field) && Object.hasOwn(row, "value"), "invalid Nifty event at line " + (lineIndex + 1))
    if (timeMs !== lastTime) fieldsAtTime.clear()
    requireArchive(!fieldsAtTime.has(row.field), "duplicate Nifty field at one media timestamp")
    fieldsAtTime.add(row.field)
    lastTime = timeMs
    revision ??= row.reader_commit
    confirmations ??= row.k
    requireArchive(row.reader_commit === revision && row.k === confirmations, "Nifty collector changed configuration within the clip")
    if (!supportedFields.has(row.field)) {
      skipped++
      continue
    }
    streams.push(validateObservationDelta({
      schema: "tft.observation.delta.v1", matchId: first.matchId, timeBasis: "match", timeMs, sequence: lineIndex,
      label: first.label, set: first.set, patch: null,
      source: {kind: "screen", streamId, version: "nifty-collector-v2-" + revision,
        evidenceId: "sha256:" + logged.hash + ":" + (lineIndex + 1)},
      fields: eventFields(row.field, row.value),
    }))
    accepted++
  }
  requireArchive(accepted > 0, "no supported Nifty events")
  return {records: streams, audit: {vodId, sourceStartMs, sourceEndMs, alignmentReference: index.alignmentReference,
    niftyEvents: accepted, outOfContractEvents: skipped, hudFrames: archived.frames.length}}
}
