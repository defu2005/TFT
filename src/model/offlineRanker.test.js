import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import test from "node:test"
import { readFileSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { spawnSync } from "node:child_process"
import { join } from "node:path"
import { tmpdir } from "node:os"
import { fileURLToPath } from "node:url"
import { decide, XP } from "../engine/decide.js"
import { assessCandidates, evaluateDataset } from "./offlineRanker.js"

const config = {
  ...JSON.parse(readFileSync(new URL("../data/fixtures/set19-live-xp/hud-config.json", import.meta.url))),
  target: { id: "ekko", cost: 3, copiesLeft: 18, champsAtCost: 9, priority: 20 },
}
const observed = value => ({ status: "observed", value })
const unknown = { status: "ambiguous", value: null }

function example(id, split, action, hp, overrides = {}) {
  return {
    schema_version: "tft.training.example.v1", id, split,
    provenance: {
      data_kind: split === "synthetic" ? "synthetic" : "vod",
      group_id: id, vod_id: `vod-${id}`, match_id: `match-${id}`, media_sha256: `media-${id}`,
      set: observed("19"), patch: observed("19.1"), pov_player_id: "self",
    },
    features: {
      stage: observed(4), view: observed("self"), phase: observed("planning"),
      self: {
        gold: observed(60), hp: observed(hp), level: observed(7), xp: observed({ current: 56, needed: 60 }),
        reroll_price: observed(2), shop: Array.from({ length: 5 }, () => observed({ kind: "empty" })),
        bench: observed({ enumeration: "complete", owner_id: observed("self"), units: [] }),
        ...overrides,
      },
    },
    label: { action, status: "observed", details: {} },
  }
}

test("the engine gates actions on observed pre-action input", () => {
  const row = example("case", "test", "buy_xp", 20)
  assert.deepEqual(assessCandidates(row, config).ranking, ["reroll", "buy_xp"])
  assert.deepEqual(assessCandidates({ ...row, label: { action: "reroll", after: row.features } }, config),
    assessCandidates(row, config))
  assert.deepEqual(assessCandidates(example("gold", "test", "buy_xp", 20, { gold: unknown }), config).ranking, [])
  assert.deepEqual(assessCandidates(example("xp", "test", "reroll", 20, { xp: unknown }), config).ranking, ["reroll"])
  assert.deepEqual(assessCandidates(example("roll", "test", "buy_xp", 20, { reroll_price: unknown }), config).ranking, ["buy_xp"])
  assert.deepEqual(assessCandidates(example("free", "test", "reroll", 20, {
    gold: observed(0), reroll_price: observed(0),
  }), config).ranking, ["reroll"])
  assert.deepEqual(assessCandidates(example("unowned", "test", "buy_xp", 20, {
    bench: observed({ enumeration: "complete", owner_id: observed("scout"), units: [] }),
  }), config).ranking, ["buy_xp"])
  assert.deepEqual(assessCandidates({ ...row, features: { ...row.features, view: observed("scout") } }, config).ranking, [])
  const shop = [...row.features.self.shop]
  shop[0] = observed({ kind: "champion", identity: observed({ id: "ekko" }), cost_tier: observed(3), price: observed(3) })
  assert.deepEqual(assessCandidates(example("in-shop", "test", "buy_xp", 20, { shop }), config).ranking, ["buy_xp"])
  assert.deepEqual(assessCandidates(example("wrong-xp", "test", "reroll", 20, {
    xp: observed({ current: 56, needed: 68 }),
  }), config).ranking, ["reroll"])
  const fullBench = observed({ enumeration: "complete", owner_id: observed("self"), units: Array.from({ length: 9 },
    (_, slot) => ({ kind: observed("champion"), position: observed({ zone: "bench", slot }) })) })
  assert.deepEqual(assessCandidates(example("full-bench", "test", "buy_xp", 20, { bench: fullBench }), config).ranking, ["buy_xp"])
})

test("the ranker learns from independent train groups and reports metrics only on grouped heldout", () => {
  const rows = [
    example("a", "train", "buy_xp", 10), example("b", "train", "reroll", 90),
    example("c", "validation", "buy_xp", 12), example("d", "test", "reroll", 88),
    example("e", "test", "buy", 12), example("f", "synthetic", "reroll", 10),
  ]
  const currentState = { gold: 60, hp: 12, level: 7, stage: 4 }
  assert.equal(decide(currentState, {}).action, XP)
  const report = evaluateDataset(rows, config, { iterations: 10 })
  assert.equal(decide(currentState, {}).action, XP)
  assert.equal(report.fit.n, 2)
  assert.equal(report.fit.status, "fitted")
  assert.equal(report.heldout.validation.engine.top1, 0)
  assert.equal(report.heldout.validation.ranker.top1, 1)
  assert.equal(report.heldout.test.observedScoped, 1)
  assert.equal(report.heldout.test.outOfScope, 1)
  assert.equal(report.heldout.test.ranker.top1, 1)
  assert.equal(report.heldout.test.ranker.actionValidity, 1)
  assert.equal(report.heldout.test.uniform.top1, 0.5)
  assert.equal(report.syntheticRows, 1)
  assert.equal(report.latency.rankerScoring.n, 10)
  assert.ok(report.latency.rankerScoring.p95Ms >= 0)
  const newLabel = { ...rows[2], label: { action: "reroll", status: "observed" } }
  assert.deepEqual(evaluateDataset([...rows.slice(0, 2), newLabel, ...rows.slice(3)], config).fit.weights,
    report.fit.weights)
})

test("the evaluation reports unavailable metrics and sample counts when heldout evidence is sparse", () => {
  const inferred = example("inferred", "validation", "reroll", 30)
  inferred.label.status = "inferred"
  const report = evaluateDataset([
    example("train", "train", "reroll", 60), inferred, example("test", "test", "buy_xp", 80, { gold: unknown }),
  ], config)
  assert.equal(report.fit.status, "unavailable")
  assert.equal(report.heldout.validation.inferredScoped, 1)
  assert.equal(report.heldout.validation.engine.top1, null)
  assert.equal(report.heldout.test.engine.top1, 0)
  assert.equal(report.heldout.test.engine.abstentionRate, 1)
  assert.equal(report.heldout.test.engine.actionValidity, null)
  assert.equal(report.heldout.test.ranker, null)
  assert.deepEqual(report.heldout.test.engineInputDiagnostics.abstentionReasons, { economy_unobserved: 1 })
  assert.equal(report.latency.rankerScoring.n, 0)
  assert.equal(report.latency.referenceScoring.n, 1000)
  assert.equal(report.latency.referenceScoring.cases, 2)
})

test("the evaluation rejects group, VOD, match, and example leakage across splits", () => {
  const train = example("train", "train", "reroll", 20)
  const heldout = example("heldout", "test", "buy_xp", 50)
  for (const field of ["group_id", "vod_id", "match_id", "media_sha256"]) {
    assert.throws(() => evaluateDataset([train, {
      ...heldout, provenance: { ...heldout.provenance, [field]: train.provenance[field] },
    }], config), /leakage/)
  }
  assert.throws(() => evaluateDataset([train, { ...heldout, id: train.id }], config), /duplicate/)
  assert.throws(() => evaluateDataset([train, { ...heldout, split: "synthetic" }], config), /provenance/)
})


test("the CLI reads the four exporter files and rejects examples filed under the wrong split", t => {
  const dir = mkdtempSync(join(tmpdir(), "tft-ranker-"))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  for (const split of ["train", "validation", "test", "synthetic"]) writeFileSync(join(dir, `${split}.jsonl`), "")
  const file = join(dir, "test.jsonl")
  const run = () => spawnSync(process.execPath, [fileURLToPath(new URL("../../scripts/evaluate-offline-ranker.js", import.meta.url)),
    "--dataset", dir, "--iterations", "5"], { encoding: "utf8" })
  const row = example("holdout", "test", "buy_xp", 20)
  writeFileSync(file, `${JSON.stringify(row)}\n`)
  const result = run()
  assert.equal(result.status, 0, result.stderr)
  const report = JSON.parse(result.stdout)
  assert.equal(report.heldout.test.engine.top1, 1)
  assert.equal(report.latency.engineCandidates.n, 5)
  assert.match(report.datasetSha256["test.jsonl"], /^[a-f0-9]{64}$/)
  writeFileSync(file, `${JSON.stringify({ ...row, split: "train" })}\n`)
  const misplaced = run()
  assert.equal(misplaced.status, 1)
  assert.match(misplaced.stderr, /test\.jsonl:1: expected split test/)
})

test("input readiness measures each prerequisite without using inferred patch rows for fit or scoring", () => {
  const inferred = example("matching-inferred", "train", "reroll", 20)
  inferred.provenance.patch.status = "inferred"
  const missing = example("missing-inputs", "train", "buy_xp", 60, { bench: unknown, reroll_price: unknown })
  const contradictory = example("different-patch", "test", "buy_xp", 60)
  contradictory.provenance.patch = { status: "inferred", value: "19.2" }
  const report = evaluateDataset([inferred, missing, contradictory], config, { iterations: 0 })
  assert.deepEqual(report.trainingInput.inputReadiness, {
    rows: 2,
    observedPatch: 1,
    matchingInferredPatch: 1,
    selfPlanning: 2,
    economy: 2,
    affordableXp: 2,
    affordableRoll: 1,
    ordinaryShop: 2,
    ownedBenchVacancy: 1,
    fixedRollTarget: true,
    bothActionInputsExceptPatch: 1,
  })
  assert.equal(report.heldout.test.inputReadiness.matchingInferredPatch, 0)
  assert.equal(report.heldout.test.inputReadiness.bothActionInputsExceptPatch, 1)
  assert.equal(report.heldout.test.engine.proposed, 0)
  assert.equal(report.fit.n, 0)
  assert.deepEqual(assessCandidates(inferred, config).ranking, [])
})

test("accepts catalog-derived shop labels only with pinned catalog and pre-action frame evidence", () => {
  const row = example("catalog", "test", "reroll", 20)
  const at = { frame: 60, pts: 90000 }
  const catalogBytes = readFileSync(new URL("../data/set19-hud.json", import.meta.url))
  const entry = JSON.parse(catalogBytes).champions.find(unit => unit.id === "elise")
  const inferred = value => ({ status: "inferred", value })
  row.features.self.shop[0] = observed({ kind: "champion",
    identity: inferred({ id: entry.id, display_name: entry.name }),
    cost_tier: inferred(entry.cost), price: observed(entry.basePrice) })
  row.provenance.before_at = at
  row.provenance.evidence = [
    { id: "now", kind: "frame", at }, { id: "later", kind: "frame", at: { frame: 61, pts: 91500 } },
    { id: "catalog", kind: "reference", locator: "src/data/set19-hud.json", sha256: createHash("sha256").update(catalogBytes).digest("hex") },
  ]
  row.provenance.feature_evidence = {
    "self.shop.0": ["now"], "self.shop.0.value.price": ["now"],
    "self.shop.0.value.identity": ["now", "catalog"], "self.shop.0.value.cost_tier": ["now", "catalog"],
  }
  assert.deepEqual(assessCandidates(row, config).ranking, ["reroll", "buy_xp"])
  const invalidCases = [
    bad => { bad.provenance.evidence[2].sha256 = "unmatched" },
    bad => { bad.provenance.feature_evidence["self.shop.0.value.cost_tier"] = ["later", "catalog"] },
    bad => { bad.provenance.feature_evidence["self.shop.0.value.identity"].push("later") },
    bad => { bad.features.self.shop[0].value.identity.value.display_name = "Gragas" },
    bad => { bad.features.self.shop[0].value.cost_tier.value = 5 },
    bad => { bad.features.self.shop[0].value.price.status = "inferred" },
  ]
  for (const mutate of invalidCases) {
    const bad = structuredClone(row)
    mutate(bad)
    assert.deepEqual(assessCandidates(bad, config).ranking, ["buy_xp"])
  }
  row.provenance.patch.status = "inferred"
  assert.equal(assessCandidates(row, config).reason, "patch_unconfirmed")
  assert.equal(evaluateDataset([row], config, { iterations: 0 }).heldout.test.inputReadiness.ordinaryShop, 1)
})
