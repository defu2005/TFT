import test from "node:test"
import assert from "node:assert/strict"
import { createArAdvisoryBridge, normalizeArVisionFrame, numOrNull } from "./arVisionBridge.js"

const realFrame = {
  schema: "tft.local_vision.ar_session.v1",
  evidence_kind: "real",
  observed_at_ms: 1000,
  hudDetected: true,
  tracker_state: "locked",
  gold: 32,
  level: 6,
  hp: 71,
  stage: "3-2",
  xp_text: "4 / 56",
  xp_current: 4,
  xp_target: 56,
  shopIcons: ["unit-a", "unit-b"],
  shopPrices: [1, 2],
}

test("readable ar_session frame maps numeric HUD values into valid advice", () => {
  const bridge = createArAdvisoryBridge()
  const result = bridge.ingestVisionFrame(realFrame, { nowMs: 1000 })

  assert.equal(result.schema, "tft.coach.ar_bridge.v1")
  assert.equal(result.unknownPolicy, "unknown != 0")
  assert.equal(result.evidenceKind, "real")
  assert.equal(result.gold, 32)
  assert.equal(result.level, 6)
  assert.deepEqual(result.xp, { text: "4 / 56", current: 4, target: 56, unknown: false })
  assert.equal(result.advice.schema, "tft.coach.advisory.v1")
  assert.equal(result.advice.evidence_kind, "real")
  assert.equal(typeof result.advice.decision.action, "number")
  assert.equal(bridge.getSession().stepCount, 1)
})

test("occlusion and lost HUD clear current values while retaining history and abstaining", () => {
  const bridge = createArAdvisoryBridge()
  bridge.ingestVisionFrame(realFrame, { nowMs: 1000 })
  const lost = bridge.ingestVisionFrame({
    schema: "tft.local_vision.frame.v1",
    evidenceKind: "real",
    tracker_state: "lost",
    hudDetected: false,
    gold: 0,
    level: 0,
    hp: 0,
    xp_current: 0,
    xp_target: 0,
  }, { nowMs: 1100 })

  assert.equal(lost.occluded, true)
  assert.equal(lost.trackerState, "lost")
  assert.equal(lost.hudDetected, false)
  assert.equal(lost.gold, null)
  assert.equal(lost.level, null)
  assert.equal(lost.hp, null)
  assert.equal(lost.xp.current, null)
  assert.equal(lost.xp.target, null)
  assert.equal(lost.advice.decision.action, 0)
  assert.equal(lost.advice.actionSensitive, false)
  assert.equal(lost.advice.nonBlockingMissingFields.includes("gold"), true)
  assert.equal(bridge.getSession().belief.fields.gold.value, null)
  assert.equal(bridge.getSession().belief.fields.gold.lastKnownValue, 32)
  assert.equal(bridge.getSession().belief.fields.gold.visibility, "occluded")
})

test("missing optional values remain null and shop slots stay marked unknown", () => {
  const normalized = normalizeArVisionFrame({
    schema: "tft.local_vision.frame.v1",
    evidence_kind: "unknown",
    hp: null,
    gold: undefined,
    level: "5",
    xp_current: null,
    xp_target: "20",
    shopIcons: [null],
    shopPrices: [null],
  }, { nowMs: 55 })

  assert.equal(normalized.hp, null)
  assert.equal(normalized.gold, null)
  assert.equal(normalized.level, null)
  assert.equal(normalized.xp.current, null)
  assert.equal(normalized.xp.target, null)
  assert.equal(normalized.xp.unknown, true)
  assert.deepEqual(normalized.shop, [{ id: null, cost: null, price: null, unknown: true }])
  assert.equal(numOrNull(null), null)
  assert.equal(numOrNull(undefined), null)
  assert.equal(numOrNull(true), null)
  assert.equal(numOrNull("0"), null)
  assert.equal(numOrNull(Number.NaN), null)
  assert.equal(numOrNull(Number.POSITIVE_INFINITY), null)
  assert.equal(numOrNull(0), 0)
})

test("real and synthetic evidence remain isolated; holdout-sealed metadata is rejected", () => {
  const bridge = createArAdvisoryBridge()
  bridge.ingestVisionFrame(realFrame, { nowMs: 100 })
  assert.throws(() => bridge.ingestVisionFrame({ ...realFrame, evidence_kind: "synthetic" }, { nowMs: 101 }), /cannot ingest synthetic/)
  assert.throws(() => normalizeArVisionFrame({ ...realFrame, evidence_kind: "holdout-sealed" }), TypeError)
  assert.throws(() => normalizeArVisionFrame({ ...realFrame, metadata: { label: "holdout_sealed" } }), TypeError)
  assert.throws(() => normalizeArVisionFrame({ ...realFrame, evidence_kind: "Synthetic" }), TypeError)
})

test("bridge can reset its immutable advisory state", () => {
  const bridge = createArAdvisoryBridge()
  bridge.ingestVisionFrame(realFrame, { nowMs: 100 })
  const reset = bridge.reset()
  assert.equal(reset.stepCount, 0)
  assert.equal(bridge.getSession(), reset)
})

test("typing an unknown session with real evidence keeps earlier belief history", () => {
  const bridge = createArAdvisoryBridge()
  bridge.ingestVisionFrame({ ...realFrame, evidence_kind: "unknown" }, { nowMs: 100 })
  bridge.ingestVisionFrame(realFrame, { nowMs: 200 })
  assert.equal(bridge.getSession().stepCount, 2)
  assert.equal(bridge.getSession().belief.fields.gold.lastKnownValue, 32)
})
