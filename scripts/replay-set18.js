import { createHash } from "node:crypto"
import { lstatSync, readFileSync } from "node:fs"
import { parseArgs } from "node:util"
import { replayHudEvidence } from "../src/ingest/hudEvidence.js"
import { observationTimeline } from "../src/ingest/observationTimeline.js"
import { auditObservations } from "../src/ingest/observations.js"
import { replayOfflineDecisions } from "../src/ingest/offlineDecisionReplay.js"

const usage = "Usage: node scripts/replay-set18.js SEALED_HUD.json [--supplement FILE] " +
  "[--knowledge FILE] [--context FILE] [--max-age-ms N] [--require-labeled-decision]"
const supplementalFields = new Set(["hp", "stage", "round", "xp", "phase"])
const maxJsonBytes = 64 * 1024 * 1024

function loadJson(path) {
  if (path === undefined) return {value: undefined, sha256: null}
  const file = lstatSync(path)
  if (!file.isFile() || file.size > maxJsonBytes) throw new Error("expected a bounded regular JSON file: " + path)
  const bytes = readFileSync(path)
  if (bytes.length !== file.size) throw new Error("input size changed while reading: " + path)
  return {value: JSON.parse(bytes.toString("utf8")), sha256: createHash("sha256").update(bytes).digest("hex")}
}

function readSupplement(input, hud) {
  if (input === undefined) return new Map()
  if (input?.schema !== "tft.hud-replay-supplement.v1" || input.hudManifestSha256 !== hud.manifestSha256 ||
      !Array.isArray(input.records) || !input.records.length ||
      input.records.some(record => record?.schema !== "tft.observation.delta.v1")) {
    throw new Error("supplement must be bound to this sealed HUD manifest and contain observations")
  }

  auditObservations(input.records, {allowDeltas: true})
  const hudAtTime = new Map(hud.frames.map(frame => [frame.timeMs, frame]))
  if (hudAtTime.size !== hud.frames.length) throw new Error("supplement requires unique HUD timestamps")
  const byTime = new Map()
  let lastTime = -1
  for (const record of input.records) {
    const hudFrame = hudAtTime.get(record.timeMs)
    if (!hudFrame || record.timeMs <= lastTime || record.source.streamId === hudFrame.source.streamId ||
        !["matchId", "label", "set", "patch", "timeBasis"].every(key => record[key] === hudFrame[key])) {
      throw new Error("supplement requires matching clip identity and strictly ordered exact HUD timestamps")
    }
    const fields = Object.entries(record.fields)
    if (!fields.every(([name, reading]) => supplementalFields.has(name) && reading.status === "observed" &&
        [undefined, "unsupported", "unknown"].includes(hudFrame.fields[name]?.status)) ||
        Object.hasOwn(record.fields, "stage") !== Object.hasOwn(record.fields, "round")) {
      throw new Error("supplement can only fill missing observed HP, paired stage/round, XP or phase")
    }
    lastTime = record.timeMs
    byTime.set(record.timeMs, record)
  }
  return byTime
}

function* withSupplement(frames, supplement, maxAgeMs) {
  for (const snapshot of observationTimeline(frames, {maxAgeMs})) {
    const record = supplement.get(snapshot.timeMs)
    if (record) {
      const fields = {...snapshot.fields}
      for (const [name, reading] of Object.entries(record.fields)) {
        fields[name] = {...reading, evidence: [{...record.source, timeMs: record.timeMs,
          sequence: record.sequence, status: reading.status}]}
      }
      snapshot.fields = fields
    }
    yield snapshot
  }
}

try {
  const {values, positionals} = parseArgs({
    allowPositionals: true,
    options: {
      supplement: {type: "string"},
      knowledge: {type: "string"},
      context: {type: "string"},
      "max-age-ms": {type: "string", default: "250"},
      "require-labeled-decision": {type: "boolean"},
      help: {type: "boolean"},
    },
  })
  if (values.help) {
    console.log(usage)
  } else {
    const maxAgeMs = Number(values["max-age-ms"])
    if (positionals.length !== 1 || !/^\d+$/.test(values["max-age-ms"]) || !Number.isSafeInteger(maxAgeMs)) {
      throw new Error(usage)
    }
    const hud = replayHudEvidence(positionals[0], {includeInputDetails: true})
    if (hud.frames[0].set !== "18") throw new Error("expected a Set 18 HUD manifest")
    const supplementInput = loadJson(values.supplement)
    const supplement = readSupplement(supplementInput.value, hud)
    const knowledge = loadJson(values.knowledge)
    const context = loadJson(values.context)
    const timeline = withSupplement(hud.frames, supplement, maxAgeMs)
    const replay = replayOfflineDecisions(timeline, {
      knowledge: knowledge.value, context: context.value, includeAbstentions: true,
    })

    const {audit, observed, shop, labels, missingSequenceNumbers, deadlineMisses} = hud.report
    const labeled = new Map((labels?.frames ?? []).map(frame => [frame.timeMs, frame]))
    const evaluatedLabelTimes = replay.decisions
      .filter(decision => labeled.has(decision.timeMs))
      .map(decision => decision.timeMs)
    const matchingHudDecisionTimes = evaluatedLabelTimes.filter(timeMs => {
      const {matched, visible, wrong, missing, emittedOnHidden} = labeled.get(timeMs)
      return matched && visible > 0 && !wrong.length && !missing.length && !emittedOnHidden.length
    })
    const labeledVideoDecision = hud.label === "real" && hud.captureMode === "video" &&
      hud.mediaEvidencePresent && matchingHudDecisionTimes.length > 0

    console.log(JSON.stringify({
      schema: "tft.set18-replay-report.v1",
      inputs: {hudManifest: hud.manifestSha256, supplement: supplementInput.sha256,
        knowledge: knowledge.sha256, context: context.sha256},
      hud: {mediaEvidencePresent: hud.mediaEvidencePresent, audit, observed, shop, labels,
        missingSequenceNumbers, deadlineMisses},
      supplementalFrames: supplement.size,
      evaluatedLabelTimes, matchingHudDecisionTimes, labeledVideoDecision, replay,
    }, null, 2))
    if (values["require-labeled-decision"] && !labeledVideoDecision) process.exitCode = 2
  }
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
