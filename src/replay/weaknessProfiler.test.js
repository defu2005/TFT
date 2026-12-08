import test from "node:test"
import assert from "node:assert/strict"
import { VALID_EVIDENCE_KINDS, validateMetaPriors, scoreLineWithPriors } from "./metaPriors.js"
import { analyzeMatchTimeline, buildWeaknessProfile, WEAKNESS_PROFILE_SCHEMA } from "./weaknessProfiler.js"

const frame = (overrides = {}) => ({ stage: "2-1", phase: "planning", gold: 20, hp: 80, item_bench: [], view_mode: "board", ...overrides })

test("metaPriors validates evidence, preserves unknown stats, and handles contested penalties", () => {
  assert.deepEqual(VALID_EVIDENCE_KINDS, ["real", "synthetic", "unknown"])
  const invalid = validateMetaPriors({ patch: "14.1", evidence_kind: "guessed", lines: [] })
  assert.equal(invalid.valid, false)
  assert.ok(invalid.errors.some((error) => error.includes("evidence_kind")))

  const outOfRange = validateMetaPriors({ patch: "14.1", evidence_kind: "real", lines: [{ lineId: "bad", avgPlace: 11, top4Rate: 55 }] })
  assert.equal(outOfRange.valid, false)

  const valid = validateMetaPriors({ patch: "14.1", evidence_kind: "real", lines: [{ comp: "duelist", line: "carry", top4Rate: 0.5 }] })
  assert.equal(valid.valid, true)
  assert.equal(valid.normalized.lines["duelist:carry"].avgPlace, null)
  assert.equal(valid.normalized.lines["duelist:carry"].winRate, null)
  assert.notEqual(valid.normalized.lines["duelist:carry"].avgPlace, 0)

  const unknownContested = scoreLineWithPriors({ lineId: "duelist:carry" }, valid, null)
  assert.equal(unknownContested.contestedKnown, false)
  assert.equal(unknownContested.contestedPenalty, null)
  assert.equal(unknownContested.metaScore, unknownContested.rawMetaScore)

  const score = scoreLineWithPriors({ lineId: "duelist:carry" }, valid, { minTotalCopies: 6, knownCopies: 6 })
  assert.ok(score.contestedKnown)
  assert.equal(score.contestedPenalty, 0.5)
  assert.ok(score.metaScore < score.rawMetaScore && score.metaScore > 0)
  assert.equal(score.evidence_kind, "real")
  assert.equal(score.unknownPolicy, "unknown != 0")

  const absent = scoreLineWithPriors({ lineId: "missing" }, { patch: "x", evidence_kind: "unknown", lines: {} })
  assert.equal(absent.metaScore, null)
})

test("all five weakness detectors trigger on concrete synthetic timelines and respect phase", () => {
  const econ = analyzeMatchTimeline({ evidence_kind: "synthetic", frames: [frame({ gold: 19 })] })
  assert.ok(econ.leaksByType.econ_interest_leak > 0)

  const carousel = analyzeMatchTimeline({ evidence_kind: "synthetic", frames: [frame({ phase: "carousel", gold: 19, hp: 20 })] })
  assert.equal(carousel.leaksByType.econ_interest_leak, 0)
  assert.equal(carousel.leaksByType.late_rolldown_panic, 0)

  const components = Array.from({ length: 4 }, (_, i) => ({ id: `c${i}`, component: true }))
  const unslammed = analyzeMatchTimeline({ frames: [
    frame({ stage: "3-1", phase: "combat", hp: 70, item_bench: components }),
    frame({ stage: "3-2", phase: "combat", hp: 65, item_bench: components }),
  ] })
  assert.ok(unslammed.leaksByType.unslammed_components_leak > 0)

  const panic = analyzeMatchTimeline({ frames: [frame({ stage: "4-2", phase: "combat", hp: 20, gold: 40 })] })
  assert.ok(panic.leaksByType.late_rolldown_panic > 0)

  const contested = analyzeMatchTimeline({ frames: [frame({
    stage: "4-1", phase: "planning", buyingTargetCarry: true, hitOdds: 0.1, pivotSignal: false,
    contestedCounts: { minTotalCopies: 6, knownCopies: 8 },
  })] })
  assert.ok(contested.leaksByType.contested_tunnel_vision > 0)

  const scouting = analyzeMatchTimeline({ frames: Array.from({ length: 6 }, () => frame({ stage: "3-1", phase: "combat" })) })
  assert.ok(scouting.leaksByType.scouting_blindspot > 0)
})

test("unknown or non-numeric HUD values are skipped without false positives", () => {
  const result = analyzeMatchTimeline({ frames: [
    frame({ gold: null }),
    frame({ gold: "" }),
    frame({ hp: false, gold: 40, phase: "combat", stage: "3-2" }),
    frame({ stage: "3-1", phase: "combat", hp: null, gold: 40, item_bench: null }),
  ] })
  assert.ok(result.skippedDueToUnknownCount >= 4)
  assert.equal(result.leaksByType.econ_interest_leak, 0)
  assert.equal(result.leaksByType.late_rolldown_panic, 0)
  assert.equal(result.leaksByType.unslammed_components_leak, 0)
})

test("accepts tft.vod.active_learning.v2 combat_phase, t_sec, string item_bench, and currentGold aliases", () => {
  const result = analyzeMatchTimeline({
    schema: "tft.vod.active_learning.v2",
    matchId: "vod-1",
    evidence_kind: "real",
    frames: [
      { t_sec: 0, stage: "3-1", combat_phase: "planning", currentGold: 19, health: 75, item_bench: ["B.F. Sword", "Chain Vest", "Needlessly Large Rod", "Tear"], view_mode: "board" },
      { t_sec: 4, stage: "3-1", combat_phase: "combat", currentGold: 10, health: 70, item_bench: ["B.F. Sword", "Chain Vest", "Needlessly Large Rod", "Tear"], view_mode: "board" },
    ],
    events: [{ type: "scout", t_sec: 4 }],
  })
  assert.equal(result.matchId, "vod-1")
  assert.equal(result.sourceSchema, "tft.vod.active_learning.v2")
  assert.equal(result.evidence_kind, "real")
  assert.ok(result.leaksByType.econ_interest_leak > 0)
  assert.ok(result.leaksByType.unslammed_components_leak > 0)
  assert.equal(result.leaksByType.scouting_blindspot, 0)
})

test("buildWeaknessProfile strictly isolates real evidence from synthetic evidence by default", () => {
  const profile = buildWeaknessProfile([
    { matchId: "real-1", evidence_kind: "real", frames: [frame({ gold: 19 }), frame({ gold: 29 })] },
    { matchId: "sim-1", evidence_kind: "synthetic", frames: [frame({ gold: 39 })] },
  ])
  assert.equal(profile.schema, WEAKNESS_PROFILE_SCHEMA)
  assert.equal(profile.primaryEvidenceKind, "real")
  assert.deepEqual(profile.evidenceKindsSeen, ["real", "synthetic"])
  assert.equal(profile.countsByEvidenceKind.real.matches, 1)
  assert.equal(profile.countsByEvidenceKind.real.leaksByType.econ_interest_leak, 2)
  assert.equal(profile.countsByEvidenceKind.synthetic.matches, 1)
  assert.equal(profile.countsByEvidenceKind.synthetic.leaksByType.econ_interest_leak, 1)
  assert.ok(profile.warnings.length > 0)
  // Top-level summary only counts real evidence, never inflated by synthetic!
  assert.equal(profile.topLeaks[0].type, "econ_interest_leak")
  assert.equal(profile.topLeaks[0].count, 2)
  assert.equal(profile.leakRatePer100Frames, 100)
})
