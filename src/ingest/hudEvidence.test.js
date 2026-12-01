import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { createHash } from "node:crypto"
import { fileURLToPath } from "node:url"
import { mkdtempSync, readFileSync, rmSync, symlinkSync, truncateSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import test from "node:test"
import { gzipSync } from "node:zlib"
import { replayHudEvidence, sealHudEvidence } from "./hudEvidence.js"

function row(frame, extra = {}) {
  return {
    hudSchema: 2, set: 18, source: "video", frame, mediaTimeMs: frame * 250,
    hudDetected: true, gold: 0, level: 5, shopSlots: [null, null, null, null, null], ...extra,
  }
}

function bundle(t, rows, labelFrames, metadata = {}) {
  const directory = mkdtempSync(join(tmpdir(), "tft-hud-"))
  t.after(() => rmSync(directory, { recursive: true, force: true }))
  const input = join(directory, "source.json")
  const manifest = join(directory, "manifest.json")
  const ocr = join(directory, "ocr.jsonl.gz")
  const index = {
    schema: "tft.hud-evidence.input.v1",
    matchId: "example", streamId: "capture", label: "synthetic", set: "18", patch: null,
    captureMode: "video", collectorVersion: "test-v1", mediaOriginMs: 1000,
    artifacts: { ocr: "ocr.jsonl.gz" },
    provenance: { reference: "internal fixture", rights: "fixture owned by project" },
    ...metadata,
  }
  if (labelFrames) {
    index.artifacts.labels = "labels.json"
    writeFileSync(join(directory, index.artifacts.labels), JSON.stringify({
      schema: "tft.hud-labels.v1", matchId: "example", streamId: "capture",
      method: "test expectations", frames: labelFrames,
    }))
  }
  writeFileSync(input, JSON.stringify(index))
  writeFileSync(ocr, gzipSync(rows.map(value => JSON.stringify(value)).join("\n")))
  return { directory, input, manifest, ocr, seal: () => writeFileSync(manifest, JSON.stringify(sealHudEvidence(input))) }
}

test("checks evidence integrity and replays unknown, observed zero and offers at original media times", t => {
  const example = bundle(t, [
    row(0, {
      shopSlots: [{ id: "TEST", cost: 3, price: null }, null, null, null, null],
      shopOptions: { 2: { id: "OFFER", price: 0 } }, endToEndLatencyMs: 9,
    }),
    row(2, { hudDetected: false, endToEndLatencyMs: 13 }),
  ])
  example.seal()
  const replay = replayHudEvidence(example.manifest)
  assert.equal(replay.frames[0].timeBasis, "media")
  assert.equal(replay.frames[0].timeMs, 1000)
  assert.equal(replay.frames[0].source.kind, "fixture")
  assert.match(replay.frames[0].source.evidenceId, /^sha256:[a-f0-9]{64}:0$/)
  assert.deepEqual(replay.frames[0].fields.gold, { status: "observed", value: 0 })
  assert.deepEqual(replay.frames[0].fields.hp, { status: "unsupported", value: null })
  assert.deepEqual(replay.frames[0].fields.shop.value.slice(0, 3), [
    { kind: "champion", id: "TEST", cost: null, price: null },
    { kind: "offer", id: "OFFER", price: 0 },
    { kind: "unknown" },
  ])
  assert.deepEqual(replay.frames[1].fields.shop, { status: "unknown", value: null })
  assert.deepEqual(replay.frames[1].fields.gold, { status: "unknown", value: null })
  assert.equal(replay.report.decision.abstained, 2)
  assert.equal(replay.report.missingSequenceNumbers, 1)
  assert.equal(replay.report.latencyMs.ocrEndToEnd.p95, 13)
  assert.equal(replay.report.labels, null)
  const changed = readFileSync(example.ocr)
  changed[0] ^= 1
  writeFileSync(example.ocr, changed)
  assert.throws(() => replayHudEvidence(example.manifest), /checksum mismatch/)
})

test("audits catalog tiers without changing observations or promoting a patch", t => {
  const sample = row(0, {shopSlots: [
    {id: "GOOD", cost: 2, price: 6}, {id: "GOOD", cost: 2, price: 0},
    {id: "MISMATCH", cost: 1, price: 2}, {id: "AMBIGUOUS", cost: 4, price: 4}, null,
  ], shopOptions: {5: {id: "OFFER", price: 0}}})
  const example = bundle(t, [sample, row(1, {hudDetected: false})])
  example.seal()
  const hudCatalog = join(example.directory, "hud-catalog.json")
  const roster = join(example.directory, "roster.json")
  const good = {id: "GOOD", name: "Known", cost: 2}
  const mismatch = {id: "MISMATCH", name: "Same champion", cost: 2}
  const ambiguous = {id: "AMBIGUOUS", name: "Different identity", cost: 4}
  writeFileSync(hudCatalog, JSON.stringify({set: 18, source: "catalog reference", champions: [good, mismatch, ambiguous]}))
  writeFileSync(roster, JSON.stringify({set: 18, source: "roster reference", contentVersion: "candidate-build",
    champions: [good, mismatch, {...ambiguous, name: "Identity collision"}]}))
  const base = replayHudEvidence(example.manifest)
  const replay = replayHudEvidence(example.manifest, {shopCatalogs: {hudCatalog, roster}})
  const report = replay.report.shopKnowledge
  assert.deepEqual(replay.frames, base.frames)
  assert.deepEqual(replay.report.decision, base.report.decision)
  assert.equal(replay.frames[0].fields.shop.value[1].price, 0)
  assert.equal(replay.frames[0].fields.shop.value[0].cost, null)
  assert.equal(report.catalogPatchVerified, false)
  assert.equal(report.slotCounts.candidate, 2)
  assert.equal(report.candidateSlotsWithPrice, 2)
  assert.equal(report.priceDiffersFromTier, 2)
  assert.equal(report.slotCounts.catalog_conflict, 1)
  assert.equal(report.slotCounts.collector_tier_conflict, 1)
  assert.equal(report.slotCounts.special_offer, 1)
  assert.equal(report.slotCounts.unknown_slot, 5)
  assert.equal(report.completeCandidateShopFrames, 0)
  assert.equal(report.examples.price_differs_from_tier.evidenceId, replay.frames[0].source.evidenceId)
  assert.match(report.roster.sha256, /^[a-f0-9]{64}$/)
})

test("scores only exact timestamps and keeps dropped, hidden and wrong readings distinct", t => {
  const example = bundle(t, [row(0, { gold: 3 }), row(2)], [
    { timeMs: 1000, values: { gold: 4, "shop.1": "empty" }, hidden: ["level"] },
    { timeMs: 1250, values: { gold: 10 }, hidden: [] },
    { timeMs: 1500, values: { gold: 0 }, hidden: [] },
  ])
  example.seal()
  const report = replayHudEvidence(example.manifest).report.labels
  assert.equal(report.matchedFrames, 2)
  assert.deepEqual(report.fields.gold, {
    visible: 3, correct: 1, wrong: 1, missing: 1, hidden: 0, emittedOnHidden: 0,
    coverage: 2 / 3, accuracy: 0.5, falseConfidentRate: 1 / 3,
  })
  assert.equal(report.fields.level.emittedOnHidden, 1)
  assert.equal(report.fields["shop.1"].coverage, 0)
})

test("rejects ambiguous observations, wrong timestamps and evidence redirects", t => {
  const example = bundle(t, [
    row(0, { shopSlots: [{ id: "TEST" }, null, null, null, null], shopOptions: { 1: { id: "OFFER" } } }),
  ])
  example.seal()
  assert.throws(() => replayHudEvidence(example.manifest), /champion and offer/)
  writeFileSync(example.ocr, gzipSync([row(1), row(0)].map(value => JSON.stringify(value)).join("\n")))
  example.seal()
  assert.throws(() => replayHudEvidence(example.manifest), /non-monotonic/)
  const source = JSON.parse(readFileSync(example.input))
  for (const filename of ["../outside", "linked.gz"]) {
    if (filename === "linked.gz") symlinkSync(example.ocr, join(example.directory, filename))
    source.artifacts.ocr = filename
    writeFileSync(example.input, JSON.stringify(source))
    assert.throws(() => sealHudEvidence(example.input), /local filename|regular file/)
  }
})

test("replays numeric video without guessing a set, shop, or missing readings", t => {
  const numeric = {
    numericHudSchema: 1, source: "video", frame: 0, mediaTimeMs: 0,
    numericFields: { gold: 0, level: null, stage: 2, round: 1, hp: 100, xp: { current: 2, needed: 6 } },
  }
  const example = bundle(t, [numeric], [
    { timeMs: 1000, values: { gold: 0, hp: 100, stage: 2, round: 1, xp: { current: 2, needed: 6 } }, hidden: ["level"] },
  ], {
    reader: "numeric-hud-v1", set: null,
    artifacts: { ocr: "ocr.jsonl.gz", media: "video.mp4", profile: "profile.json" },
  })
  assert.throws(example.seal, /ENOENT/)
  const media = join(example.directory, "video.mp4")
  writeFileSync(media, "MP4 placeholder")
  writeFileSync(join(example.directory, "profile.json"), "{}")
  example.seal()
  const replay = replayHudEvidence(example.manifest)
  assert.equal(replay.frames[0].set, null)
  assert.deepEqual(replay.frames[0].fields.level, { status: "unknown", value: null })
  assert.deepEqual(replay.frames[0].fields.shop, { status: "unsupported", value: null })
  assert.equal(replay.report.shop.slots, 0)
  assert.equal(replay.report.decision.abstained, 1)
  assert.equal(replay.report.labels.fields.xp.correct, 1)
  numeric.numericFields.round = null
  writeFileSync(example.ocr, gzipSync(JSON.stringify(numeric)))
  example.seal()
  assert.throws(() => replayHudEvidence(example.manifest), /stage and round/)
  writeFileSync(example.ocr, gzipSync(JSON.stringify(row(0))))
  example.seal()
  assert.throws(() => replayHudEvidence(example.manifest), /invalid numeric HUD/)
})

test("seals large recording media and detects same-size modification", t => {
  const example = bundle(t, [row(0)], null, { artifacts: { ocr: "ocr.jsonl.gz", media: "video.mp4" } })
  const media = join(example.directory, "video.mp4")
  const size = 64 * 1024 * 1024 + 1
  writeFileSync(media, "original")
  truncateSync(media, size)
  example.seal()
  assert.equal(JSON.parse(readFileSync(example.manifest)).artifacts.media.bytes, size)
  assert.ok(replayHudEvidence(example.manifest).report.storageBytes > size)
  writeFileSync(media, "modified")
  truncateSync(media, size)
  assert.throws(() => replayHudEvidence(example.manifest), /checksum mismatch for media/)
})

test("Set 18 CLI keeps supplemental evidence on its exact HUD frame and reports label overlap", t => {
  const champion = {id: "TEST", cost: 1, price: 0}
  const shopSlots = Array.from({length: 5}, () => champion)
  const example = bundle(t, [row(0, {level: 1, shopSlots}), row(1, {level: 1, shopSlots})],
    [{timeMs: 1000, values: {gold: 0, "price.1": 0}, hidden: []}],
    {patch: "18.7"})
  example.seal()
  const manifestHash = createHash("sha256").update(readFileSync(example.manifest)).digest("hex")
  const identity = {matchId: "example", label: "synthetic", set: "18", patch: "18.7", timeBasis: "media"}
  const observed = value => ({status: "observed", value})
  const supplement = {
    schema: "tft.hud-replay-supplement.v1", hudManifestSha256: manifestHash,
    records: [{
      schema: "tft.observation.delta.v1", ...identity, timeMs: 1000, sequence: 0,
      source: {kind: "fixture", streamId: "supplement", version: "test-v1", evidenceId: "supplement-0"},
      fields: {hp: observed(20), stage: observed(1), round: observed(1),
        xp: observed({current: 0, needed: 2}), phase: observed("planning")},
    }],
  }
  const knowledge = {
    schema: "tft.economy-knowledge.v1", label: identity.label, set: identity.set, patch: identity.patch,
    status: "synthetic", references: ["rules-test"],
    mechanics: {buyXpCost: 4, rerollCost: 2, interestStep: 10, maxInterest: 5},
    profile: {maxCost: 1, shopOdds: [null, [1]], poolCopies: [0, 30], champsPerCost: [0, 1]},
    roster: [{id: "TEST", cost: 1}],
  }
  const context = {
    schema: "tft.offline-decision-context.v1", ...identity, patchEvidenceId: "patch-test",
    frames: [1000, 1250].map(timeMs => ({
      timeMs, evidenceId: "context-" + timeMs, board: [], bench: Array(9).fill(null),
      freeRolls: 0, target: null, shop: Array.from({length: 5}, () => ({id: "TEST", priority: 2, takenByOthers: 0})),
    })),
  }
  const file = (name, value) => {
    const path = join(example.directory, name + ".json")
    writeFileSync(path, JSON.stringify(value))
    return path
  }
  const script = fileURLToPath(new URL("../../scripts/replay-set18.js", import.meta.url))
  const run = (...flags) => spawnSync(process.execPath, [script, example.manifest,
    "--supplement", file("supplement", supplement),
    "--knowledge", file("knowledge", knowledge),
    "--context", file("context", context), ...flags], {encoding: "utf8"})

  const result = run()
  assert.equal(result.status, 0, result.stderr)
  const report = JSON.parse(result.stdout)
  assert.deepEqual(report.evaluatedLabelTimes, [1000])
  assert.deepEqual(report.matchingHudDecisionTimes, [1000])
  assert.equal(report.replay.decisions[0].action, "buy")
  assert.deepEqual(report.replay.decisions[0].fieldEvidenceIds.phase, ["supplement-0"])
  assert.deepEqual(report.replay.abstentions, [{timeMs: 1250, reasons: ["hp", "stage", "phase", "round", "xp"]}])
  assert.equal(run("--require-labeled-decision").status, 2)

  const labelsPath = join(example.directory, "labels.json")
  const labels = JSON.parse(readFileSync(labelsPath, "utf8"))
  labels.frames[0].values["price.1"] = 1
  writeFileSync(labelsPath, JSON.stringify(labels))
  example.seal()
  supplement.hudManifestSha256 = createHash("sha256").update(readFileSync(example.manifest)).digest("hex")
  const disagreement = JSON.parse(run().stdout)
  assert.deepEqual(disagreement.hud.labels.frames[0].wrong, ["price.1"])
  assert.deepEqual(disagreement.evaluatedLabelTimes, [1000])
  assert.deepEqual(disagreement.matchingHudDecisionTimes, [])

  supplement.records[0].timeMs = 1001
  const shifted = run()
  assert.equal(shifted.status, 1)
  assert.match(shifted.stderr, /exact HUD timestamps/)
  supplement.hudManifestSha256 = "different"
  assert.match(run().stderr, /bound to this sealed HUD manifest/)
})
