import assert from "node:assert/strict"
import test from "node:test"
import { observationTimeline } from "./observationTimeline.js"
import { replayOfflineDecisions } from "./offlineDecisionReplay.js"

const observed = value => ({status: "observed", value})

function sample() {
  const scope = {matchId: "match-1", label: "synthetic", set: "18", patch: "1.0", timeBasis: "match"}
  const row = {
    schema: "tft.observation.v1", ...scope, timeMs: 10, sequence: 1,
    source: {kind: "fixture", streamId: "test", version: "v1", evidenceId: "observation-1"},
    fields: {
      gold: observed(0), hp: observed(20), level: observed(1), stage: observed(1), round: observed(1),
      xp: observed({current: 0, needed: 2}), phase: observed("planning"),
      shop: observed([{kind: "champion", id: "UNIT", cost: 1, price: 0},
        ...Array.from({length: 4}, () => ({kind: "empty"}))]),
    },
  }
  const knowledge = {
    schema: "tft.economy-knowledge.v1", label: scope.label, set: scope.set, patch: scope.patch,
    status: "synthetic", references: ["rules-test"],
    mechanics: {buyXpCost: 4, rerollCost: 2, interestStep: 10, maxInterest: 5},
    profile: {maxCost: 1, shopOdds: [null, [1]], poolCopies: [0, 30], champsPerCost: [0, 1]},
    roster: [{id: "UNIT", cost: 1}],
  }
  const context = {
    schema: "tft.offline-decision-context.v1", ...scope, patchEvidenceId: "patch-test",
    frames: [{timeMs: 10, evidenceId: "context-1", board: [], bench: Array(9).fill(null),
      freeRolls: 0, target: null, shop: [{id: "UNIT", priority: 2, takenByOthers: 0}, null, null, null, null]}],
  }
  return {row, knowledge, context}
}

function timeline(row) {
  return [...observationTimeline([row], {maxAgeMs: 0})]
}

test("calls the engine only when full exact context and rules match the synthetic snapshot", () => {
  const {row, knowledge, context} = sample()
  const report = replayOfflineDecisions(timeline(row), {knowledge, context})
  assert.equal(report.label, "synthetic")
  assert.equal(report.evaluated, 1)
  assert.equal(report.accuracy, null)
  assert.equal(report.decisions[0].action, "buy")
  assert.equal(report.decisions[0].slot, 0)
  assert.match(report.decisions[0].explanation.text, /giá 0/)
  assert.deepEqual(report.decisions[0].fieldEvidenceIds.shop, ["observation-1"])
  assert.equal(report.decisions[0].contextEvidenceId, "context-1")
})

test("abstains for unknown fields, candidate rules, mismatched patch and context from another timestamp", () => {
  const {row, knowledge, context} = sample()
  row.fields.hp = {status: "unknown", value: null}
  row.fields.phase = observed("combat")
  context.frames[0].timeMs = 9
  const result = replayOfflineDecisions(timeline(row), {knowledge: {...knowledge, status: "candidate"}, context})
  assert.deepEqual({...result.reasons}, {hp: 1, not_planning: 1, knowledge_candidate: 1, exact_context_missing: 1})
  assert.equal(result.evaluated, 0)
  assert.equal(replayOfflineDecisions(timeline(row), {knowledge: {...knowledge, patch: "1.1"}, context})
    .reasons.knowledge_mismatch, 1)
})

test("refuses incomplete rules and blocks stale evidence or missing board instead of filling values", () => {
  const {row, knowledge, context} = sample()
  delete context.frames[0].board
  assert.equal(replayOfflineDecisions(timeline(row), {knowledge, context}).reasons.context_board, 1)
  assert.throws(() => replayOfflineDecisions(timeline(row), {knowledge: {...knowledge, profile: {}}, context}), /complete odds/)
  const [snapshot] = timeline(row)
  snapshot.fields.hp.evidence[0].timeMs = 9
  assert.throws(() => replayOfflineDecisions([snapshot], {knowledge, context}), /stale observed evidence/)
})

test("resolves a missing tier only from matching knowledge and keeps price evidence independent", () => {
  const {row, knowledge, context} = sample()
  row.fields.shop.value[0].cost = null
  const snapshots = timeline(row)
  const report = replayOfflineDecisions(snapshots, {knowledge, context})
  assert.equal(report.decisions[0].action, "buy")
  assert.deepEqual(report.decisions[0].rosterTiers, [{slot: 0, id: "UNIT", cost: 1}])
  assert.deepEqual(report.decisions[0].fieldEvidenceIds.shop, ["observation-1"])
  assert.equal(snapshots[0].fields.shop.value[0].cost, null)

  const candidate = replayOfflineDecisions(snapshots, {
    knowledge: {...knowledge, status: "candidate"}, context, includeAbstentions: true,
  })
  assert.deepEqual(candidate.abstentions, [{timeMs: 10, reasons: ["shop[0]", "knowledge_candidate"]}])
  const wrongPatch = replayOfflineDecisions(snapshots, {knowledge: {...knowledge, patch: "1.1"}, context})
  assert.deepEqual({...wrongPatch.reasons}, {"shop[0]": 1, knowledge_mismatch: 1})

  row.fields.shop.value[0].price = null
  assert.equal(replayOfflineDecisions(timeline(row), {knowledge, context}).reasons["shop[0]"], 1)

  row.fields.shop.value[0] = {kind: "champion", id: "UNIT", cost: 2, price: 0}
  assert.equal(replayOfflineDecisions(timeline(row), {knowledge, context}).reasons.roster_shop_mismatch, 1)
})
