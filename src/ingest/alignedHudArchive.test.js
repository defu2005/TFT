import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import test from "node:test"
import { readAlignedHudArchive } from "./alignedHudArchive.js"
import { sealHudEvidence } from "./hudEvidence.js"
import { observationTimeline } from "./observationTimeline.js"
import { auditObservations, validateObservationDelta } from "./observations.js"

function fixture(t) {
  const directory = mkdtempSync(join(tmpdir(), "tft-hud-alignment-"))
  t.after(() => rmSync(directory, {recursive: true, force: true}))
  function write(name, content) {
    writeFileSync(join(directory, name), content)
    return {file: name, sha256: createHash("sha256").update(content).digest("hex")}
  }
  const source = "clip-2924500482-03180.mp4"
  const event = (field, value, t_file_s) => ({
    schemaVersion: 2, field, value, t_file_s, k: 3, src: "ocr", source, reader_commit: "1234abc",
  })
  const rows = [event("stage", "2-1", 0), event("gold", 3, 0.1), event("xp", [0, 2], 0.2),
    event("timer", 29, 0.2), event("stage", null, 0.4)]
  const hudRows = [0,250,500].map((mediaTimeMs, frame) => ({
    hudSchema: 2, source: "video", set: 18, frame, mediaTimeMs, hudDetected: true,
    gold: 5, level: 5, shopSlots: [null,null,null,null,null],
  }))
  write("hud.jsonl", hudRows.map(JSON.stringify).join("\n"))
  const input = {
    schema: "tft.hud-evidence.input.v1", matchId: "archive", streamId: "hud", label: "real",
    captureMode: "video", set: "18", patch: null, collectorVersion: "test",
    mediaOriginMs: 3180000, artifacts: {ocr: "hud.jsonl"},
    provenance: {reference: "unit test", rights: "project-owned sample"},
  }
  write("hud-input.json", JSON.stringify(input))
  const alignment = {
    schema: "tft.hud-archive-alignment.v1", vodId: "2924500482", sourceStartMs: 3180000,
    sourceEndMs: 3181000, alignmentReference: "same documented cut",
    hud: write("manifest.json", JSON.stringify(sealHudEvidence(join(directory, "hud-input.json")))),
  }
  const path = join(directory, "alignment.json")
  const save = (events = rows, changes = {}) => {
    const nifty = {...write("nifty.jsonl", events.map(JSON.stringify).join("\n")), source}
    write("alignment.json", JSON.stringify({...alignment, nifty, ...changes}))
  }
  save()
  return {path, directory, rows, save}
}

test("aligns sparse field events without turning absence into a new reading", t => {
  const {path} = fixture(t)
  const {records, audit} = readAlignedHudArchive(path)
  assert.equal(audit.niftyEvents, 4)
  assert.equal(audit.outOfContractEvents, 1)
  assert.equal(records[0].timeMs, 0)
  const [stage, gold] = records.filter(record => record.schema === "tft.observation.delta.v1")
  assert.deepEqual(Object.keys(stage.fields), ["stage", "round"])
  assert.deepEqual(Object.keys(gold.fields), ["gold"])
  assert.throws(() => auditObservations(records), /unsupported schema/)
  assert.throws(() => validateObservationDelta({...gold, fields: {}}), /empty delta/)
  const states = [...observationTimeline(records, {maxAgeMs: 250, alignedMatchClock: true})]
  const otherField = states.find(state => state.timeMs === 100)
  assert.equal(otherField.fields.stage.value, 2)
  assert.equal(otherField.fields.stage.evidence[0].timeMs, 0)
  assert.equal(otherField.fields.gold.status, "conflict")
  assert.equal(states.find(state => state.timeMs === 251).fields.stage.status, "stale")
  assert.equal(states.find(state => state.timeMs === 400).fields.stage.status, "unknown")
  assert.ok(states.every(state => !state.readiness.legacyReplayReady))
})

test("rejects an altered artifact, a different VOD cut and repeated fields", t => {
  const {path, directory, rows, save} = fixture(t)
  writeFileSync(join(directory, "nifty.jsonl"), "{}")
  assert.throws(() => readAlignedHudArchive(path), /checksum mismatch/)
  save(rows, {sourceStartMs: 3181000, sourceEndMs: 3182000})
  assert.throws(() => readAlignedHudArchive(path), /does not match/)
  save([rows[0], rows[0], ...rows.slice(1)])
  assert.throws(() => readAlignedHudArchive(path), /duplicate Nifty field/)
})
