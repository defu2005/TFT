import test from "node:test"
import assert from "node:assert/strict"
import { createAdvisorySession, stepAdvisorySession } from "./advisoryOrchestrator.js"

const target = { id: "target", cost: 1, priority: 2, copiesLeft: 8, champsAtCost: 29 }

test("multi-tick visibility transition is immutable and prompts on urgent missing shop", () => {
  const session = createAdvisorySession()
  const first = stepAdvisorySession(session, {
    gold: 20,
    level: 5,
    hp: 20,
    stage: 3,
    shop: [null, null, null, null, null],
  }, { target }, 100)
  const firstBelief = first.session.belief
  const second = stepAdvisorySession(first.session, {
    shop: { visibility: "occluded" },
  }, { target }, 200)

  assert.equal(session.stepCount, 0)
  assert.equal(first.session.stepCount, 1)
  assert.equal(second.session.stepCount, 2)
  assert.equal(first.session.belief, firstBelief)
  assert.equal(first.session.belief.fields.shop.visibility, "visible")
  assert.equal(second.session.belief.fields.shop.visibility, "occluded")
  assert.equal(second.advisory.actionSensitive, true)
  assert.match(second.advisory.promptUserHint, /shop/i)
  assert.equal(second.advisory.unknownPolicy, "unknown != 0")
})

test("TTL expiry clears expired shop and gold without treating them as zero", () => {
  const session = createAdvisorySession({ maxStalenessMs: 50 })
  const first = stepAdvisorySession(session, {
    gold: 40,
    level: 5,
    hp: 70,
    stage: 3,
    shop: [{ id: "unit", cost: 1, priority: 1 }, null, null, null, null],
  }, {}, 100)
  const expired = stepAdvisorySession(first.session, {}, {}, 151)
  assert.equal(expired.session.belief.fields.gold.stalenessMs, 51)
  assert.equal(expired.advisory.decision.action, 0)
  assert.equal(expired.session.belief.fields.gold.value, 40)
  assert.equal(expired.session.belief.fields.shop.slots[0].stalenessMs, 51)
  assert.equal(expired.advisory.unknownPolicy, "unknown != 0")
  assert.equal(expired.advisory.actionSensitive, false)
  assert.equal(expired.advisory.nonBlockingMissingFields.includes("gold"), true)
  assert.equal(expired.advisory.nonBlockingMissingFields.includes("shop"), true)
})

test("candidate lines rank strong uncontested priors and put null scores last", () => {
  const session = createAdvisorySession({
    priors: {
      patch: "test",
      evidence_kind: "real",
      lines: [
        { lineId: "strong", avgPlace: 2, top4Rate: 0.8, winRate: 0.3 },
        { lineId: "contested", avgPlace: 2, top4Rate: 0.8, winRate: 0.3 },
      ],
    },
  })
  const result = stepAdvisorySession(session, {}, {
    candidateLines: [
      { lineId: "contested", contestedCounts: { minTotalCopies: 10, poolSize: 12 } },
      { lineId: "missing" },
      { lineId: "strong", contestedCounts: { minTotalCopies: 0, poolSize: 12 } },
    ],
  }, 1)
  const lines = result.advisory.lineEvaluation
  assert.deepEqual(lines.map(line => line.lineId), ["strong", "contested", "missing"])
  assert.equal(lines[0].metaScore > lines[1].metaScore, true)
  assert.equal(lines[2].metaScore, null)
})

test("invalid evidence kind throws and non-blocking missing field remains non-sensitive", () => {
  assert.throws(() => createAdvisorySession({ evidence_kind: "guess" }), TypeError)
  const session = createAdvisorySession()
  const result = stepAdvisorySession(session, { hp: 80 }, {}, 10)
  assert.equal(result.advisory.actionSensitive, false)
  assert.equal(result.advisory.promptUserHint, null)
  assert.equal(result.advisory.nonBlockingMissingFields.includes("gold"), true)
})

test("audit regressions: rejects real+synthetic mixing, invalid priors, null context/lines safely", () => {
  const syntheticPriors = { patch: "test", evidence_kind: "synthetic", lines: [{ lineId: "l1", avgPlace: 3 }] }
  assert.throws(() => createAdvisorySession({ evidence_kind: "real", priors: syntheticPriors }), TypeError)
  assert.throws(() => createAdvisorySession({ priors: { patch: "", evidence_kind: "bad", lines: [] } }), TypeError)

  const realSession = createAdvisorySession({
    evidence_kind: "real",
    priors: { patch: "test", evidence_kind: "real", lines: [{ lineId: "l1", avgPlace: 3, _order: 99 }] },
  })
  assert.throws(() => stepAdvisorySession(realSession, { gold: 20 }, { evidence_kind: "synthetic" }, 10), TypeError)

  const res = stepAdvisorySession(realSession, { gold: 20, hp: 80, level: 5 }, null, null)
  assert.equal(res.advisory.priorsEvidenceKind, "real")
  assert.equal(typeof res.advisory.updatedAtMs, "number")

  const lineRes = stepAdvisorySession(realSession, {}, {
    candidateLines: [null, { lineId: "l1", _order: 7 }],
  }, 50)
  assert.equal(lineRes.advisory.lineEvaluation.length, 2)
  assert.equal(lineRes.advisory.lineEvaluation[0].lineId, "l1")
  assert.equal(lineRes.advisory.lineEvaluation[0]._order, 7)
})
