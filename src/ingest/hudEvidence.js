import { createHash } from "node:crypto"
import { openSync, closeSync, fstatSync, lstatSync, readSync } from "node:fs"
import { basename, dirname, join } from "node:path"
import { gunzipSync } from "node:zlib"
import { performance } from "node:perf_hooks"
import { assessObservation, auditObservations } from "./observations.js"

const MAX_ARTIFACT_BYTES = 64 * 1024 * 1024
const fields = ["gold", "level", "hp", "stage", "round", "xp", "shop"]
const artifactNames = ["ocr", "media", "labels"]

function requireEvidence(condition, message) {
  if (!condition) throw new Error("HUD evidence: " + message)
}

function integer(value, min = 0) {
  return Number.isSafeInteger(value) && value >= min
}

function text(value) {
  return typeof value === "string" && value.trim().length > 0
}

function token(value) {
  return typeof value === "string" && /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(value)
}

function record(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value)
}

function sha256(bytes) {
  return createHash("sha256").update(bytes).digest("hex")
}

function readArtifact(directory, name) {
  requireEvidence(typeof name === "string" && /^[A-Za-z0-9][A-Za-z0-9._-]{0,254}$/.test(name),
    "artifact must be a local filename")
  const path = join(directory, name)
  const entry = lstatSync(path)
  requireEvidence(entry.isFile() && entry.size <= MAX_ARTIFACT_BYTES, name + " is not a bounded regular file")
  const fd = openSync(path, "r")
  try {
    const file = fstatSync(fd)
    requireEvidence(file.dev === entry.dev && file.ino === entry.ino, name + " changed while opening")
    // Read exactly the indexed size, plus at most one byte to detect growth.
    const bytes = Buffer.alloc(entry.size + 1)
    let offset = 0
    while (offset < bytes.length) {
      const count = readSync(fd, bytes, offset, bytes.length - offset, null)
      if (count === 0) break
      offset += count
    }
    requireEvidence(offset === entry.size, name + " changed size while reading")
    return bytes.subarray(0, offset)
  } finally {
    closeSync(fd)
  }
}

function readIndex(indexPath, sealed) {
  const directory = dirname(indexPath)
  const index = JSON.parse(readArtifact(directory, basename(indexPath)).toString("utf8"))
  requireEvidence(record(index) && index.schema === (sealed ? "tft.hud-evidence.v1" : "tft.hud-evidence.input.v1"),
    "invalid evidence index")
  requireEvidence(token(index.matchId) && token(index.streamId) && token(index.collectorVersion) &&
    ["real", "synthetic"].includes(index.label) && ["video", "images"].includes(index.captureMode) && index.set === "18" &&
    (index.patch === null || token(index.patch)) && integer(index.mediaOriginMs), "invalid source metadata")
  requireEvidence(record(index.provenance) && text(index.provenance.reference) && text(index.provenance.rights),
    "source reference and rights are required")
  requireEvidence(record(index.artifacts) && Object.hasOwn(index.artifacts, "ocr") &&
    Object.keys(index.artifacts).every(name => artifactNames.includes(name)), "invalid artifact list")
  return { directory, index }
}

export function sealHudEvidence(inputPath) {
  const { directory, index } = readIndex(inputPath, false)
  const artifacts = {}
  for (const [kind, file] of Object.entries(index.artifacts)) {
    const bytes = readArtifact(directory, file)
    artifacts[kind] = { file, bytes: bytes.length, sha256: sha256(bytes) }
  }
  requireEvidence(new Set(Object.values(artifacts).map(artifact => artifact.file)).size === Object.keys(artifacts).length,
    "artifact filenames must be distinct")
  return { ...index, schema: "tft.hud-evidence.v1", artifacts }
}

function jsonLines(bytes, filename) {
  const data = filename.endsWith(".gz") ? gunzipSync(bytes, { maxOutputLength: MAX_ARTIFACT_BYTES }) : bytes
  return data.toString("utf8").split(/\r?\n/).flatMap((line, i) => {
    if (!line.trim()) return []
    try {
      return [JSON.parse(line)]
    } catch {
      throw new Error("HUD evidence: invalid OCR JSON on line " + (i + 1))
    }
  })
}

function field(value, missing = "unknown") {
  return value == null ? { status: missing, value: null } : { status: "observed", value }
}

function slotPrice(slot) {
  return slot.price == null ? null : slot.price
}

function decodeHud(row, index, artifactHash, decoderVersion) {
  requireEvidence(record(row) && row.hudSchema === 2 && row.set === 18 && row.source === (index.captureMode === "video" ? "video" : "image") &&
    integer(row.frame) && integer(row.mediaTimeMs) && integer(index.mediaOriginMs + row.mediaTimeMs) &&
    typeof row.hudDetected === "boolean" && Array.isArray(row.shopSlots) && row.shopSlots.length === 5,
    "expected a Set 18 HUD v2 row for the declared capture mode")
  const options = row.shopOptions ?? {}
  requireEvidence(record(options) && Object.keys(options).every(key => /^[1-5]$/.test(key)), "invalid offer slots")
  const slots = row.shopSlots.map((slot, i) => {
    if (!row.hudDetected) return { kind: "unknown" }
    const offer = options[i + 1]
    requireEvidence(!(slot != null && offer != null), "champion and offer in one slot")
    if (offer != null) {
      requireEvidence(record(offer), "invalid offer")
      return { kind: "offer", id: offer.id, price: slotPrice(offer) }
    }
    if (slot == null) return { kind: "unknown" }
    requireEvidence(record(slot), "invalid champion slot")
    return { kind: "champion", id: slot.id, cost: null, price: slotPrice(slot) }
  })

  return {
    schema: "tft.observation.v1", matchId: index.matchId, label: index.label, set: index.set, patch: index.patch,
    timeBasis: "media", timeMs: index.mediaOriginMs + row.mediaTimeMs, sequence: row.frame,
    source: {
      kind: index.label === "synthetic" ? "fixture" : "screen", streamId: index.streamId,
      version: decoderVersion, evidenceId: "sha256:" + artifactHash + ":" + row.frame,
    },
    fields: {
      gold: field(row.hudDetected ? row.gold : null), level: field(row.hudDetected ? row.level : null),
      hp: field(null, "unsupported"), stage: field(null, "unsupported"),
      round: field(null, "unsupported"), xp: field(null, "unsupported"),
      shop: field(slots.some(slot => slot.kind !== "unknown") ? slots : null),
    },
  }
}

function percentiles(values) {
  if (!values.length) return null
  values.sort((a, b) => a - b)
  const percentile = fraction => values[Math.ceil(fraction * values.length) - 1]
  return { samples: values.length, p50: percentile(0.5), p95: percentile(0.95), p99: percentile(0.99) }
}

function emittedValues(observation) {
  const values = {}
  for (const [name, value] of Object.entries(observation?.fields ?? {})) {
    if (value.status !== "observed") continue
    if (name !== "shop") {
      values[name] = value.value
      continue
    }
    value.value.forEach((slot, i) => {
      if (slot.kind === "unknown") return
      values["shop." + (i + 1)] = slot.id == null ? slot.kind : slot.kind + ":" + slot.id
      if (slot.price != null) values["price." + (i + 1)] = slot.price
    })
  }
  return values
}

function labelKey(name) {
  return ["gold", "level", "hp", "stage", "round", "xp"].includes(name) || /^(shop|price)\.[1-5]$/.test(name)
}

function labelValue(name, value) {
  if (name.startsWith("shop.")) {
    return value === "empty" || (typeof value === "string" &&
      /^(champion|offer):[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(value))
  }
  if (name === "xp") {
    return record(value) && Object.keys(value).length === 2 && integer(value.current) &&
      integer(value.needed, 1) && value.current <= value.needed
  }
  return integer(value, ["level", "stage", "round"].includes(name) ? 1 : 0)
}

function isLabelMatch(key, actual, expected) {
  if (key === "xp") return actual.current === expected.current && actual.needed === expected.needed
  return actual === expected
}

function scoreLabels(labels, frames, index) {
  requireEvidence(record(labels) && labels.schema === "tft.hud-labels.v1" &&
    labels.matchId === index.matchId && labels.streamId === index.streamId && text(labels.method) &&
    Array.isArray(labels.frames) && labels.frames.length > 0, "invalid labels or source alignment")
  const byTime = new Map(frames.map(frame => [frame.timeMs, frame]))
  requireEvidence(byTime.size === frames.length, "labels require unique media timestamps")
  const counts = new Map()
  let matchedFrames = 0
  let previousTime = -1
  for (const label of labels.frames) {
    requireEvidence(record(label) && integer(label.timeMs) && label.timeMs > previousTime &&
      record(label.values) && Array.isArray(label.hidden), "invalid or unordered label frame")
    previousTime = label.timeMs
    const expected = Object.keys(label.values)
    const labeledKeys = [...expected, ...label.hidden]
    requireEvidence(labeledKeys.length > 0 && new Set(labeledKeys).size === labeledKeys.length &&
      labeledKeys.every(labelKey) && expected.every(key => labelValue(key, label.values[key])),
    "invalid fields in label frame")
    const observation = byTime.get(label.timeMs)
    if (observation) matchedFrames++
    const emitted = emittedValues(observation)
    for (const key of labeledKeys) {
      if (!counts.has(key)) counts.set(key, { visible: 0, correct: 0, wrong: 0, missing: 0, hidden: 0, emittedOnHidden: 0 })
      const count = counts.get(key)
      if (!Object.hasOwn(label.values, key)) {
        count.hidden++
        if (Object.hasOwn(emitted, key)) count.emittedOnHidden++
      } else {
        count.visible++
        if (!Object.hasOwn(emitted, key)) count.missing++
        else if (isLabelMatch(key, emitted[key], label.values[key])) count.correct++
        else count.wrong++
      }
    }
  }
  return {
    labeledFrames: labels.frames.length, matchedFrames,
    fields: Object.fromEntries([...counts].map(([name, count]) => {
      const emitted = count.correct + count.wrong
      return [name, {
        ...count, coverage: count.visible ? emitted / count.visible : null,
        accuracy: emitted ? count.correct / emitted : null,
        falseConfidentRate: count.visible + count.hidden ?
          (count.wrong + count.emittedOnHidden) / (count.visible + count.hidden) : null,
      }]
    })),
  }
}

export function replayHudEvidence(indexPath) {
  const { directory, index } = readIndex(indexPath, true)
  let ocr
  let labels
  let storageBytes = 0
  const names = new Set()
  for (const [kind, artifact] of Object.entries(index.artifacts)) {
    requireEvidence(record(artifact) && integer(artifact.bytes) &&
      typeof artifact.sha256 === "string" && /^[a-f0-9]{64}$/.test(artifact.sha256) &&
      !names.has(artifact.file), "invalid artifact record")
    names.add(artifact.file)
    const bytes = readArtifact(directory, artifact.file)
    requireEvidence(bytes.length === artifact.bytes && sha256(bytes) === artifact.sha256, "checksum mismatch for " + kind)
    storageBytes += bytes.length
    if (kind === "ocr") ocr = jsonLines(bytes, artifact.file)
    if (kind === "labels") labels = JSON.parse(bytes.toString("utf8"))
  }
  const decodeMs = []
  const decoderVersion = "hud-evidence-v1"
  const frames = ocr.map(row => {
    const start = performance.now()
    const frame = decodeHud(row, index, index.artifacts.ocr.sha256, decoderVersion)
    decodeMs.push(performance.now() - start)
    return frame
  })
  const audit = auditObservations(frames)
  const observed = Object.fromEntries(fields.map(name => [name, 0]))
  const shop = { slots: 0, known: 0, priced: 0 }
  const decision = { evaluated: 0, abstained: 0, reasons: {} }
  for (const frame of frames) {
    for (const name of fields) {
      if (frame.fields[name].status === "observed") observed[name]++
    }
    shop.slots += 5
    for (const slot of frame.fields.shop.value ?? []) {
      if (slot.kind !== "unknown") shop.known++
      if (slot.price != null) shop.priced++
    }
    // The production HUD adapter cannot supply HP or stage. Do not enter the legacy engine,
    // which coerces absent values and uses an unverified default profile for Set 18.
    decision.abstained++
    const readiness = assessObservation(frame)
    const reasons = readiness.missing.length ? readiness.missing : ["specialOfferUnsupported"]
    for (const reason of reasons) decision.reasons[reason] = (decision.reasons[reason] ?? 0) + 1
  }
  const latency = key => percentiles(ocr.map(row => row[key]).filter(value => Number.isFinite(value) && value >= 0))
  return {
    schema: "tft.hud-evidence.replay.v1",
    matchId: index.matchId, streamId: index.streamId, label: index.label, collectorVersion: index.collectorVersion,
    decoderVersion, captureMode: index.captureMode, mediaEvidencePresent: Object.hasOwn(index.artifacts, "media"), frames,
    report: {
      audit, observed, shop, decision, storageBytes,
      ocrErrors: ocr.filter(row => row.error || row.priceOcrError || row.shopOptionOcrError).length,
      missingSequenceNumbers: frames.at(-1).sequence - frames[0].sequence + 1 - frames.length,
      latencyMs: {
        capture: latency("captureLatencyMs"), recognition: latency("recognitionLatencyMs"),
        ocrProcessing: latency("processingLatencyMs"),
        ocrEndToEnd: latency("endToEndLatencyMs"), adapterDecode: percentiles(decodeMs),
      },
      labels: labels === undefined ? null : scoreLabels(labels, frames, index),
    },
  }
}
