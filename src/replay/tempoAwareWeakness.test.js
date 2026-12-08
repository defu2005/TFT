import test from "node:test"
import assert from "node:assert/strict"
import { analyzeTimelineWithTempoContext, classifyEconIntent } from "./tempoAwareWeakness.js"

const planning = (fields) => ({ phase: "planning", stage: "2-1", hp: 80, ...fields })

test("held pairs and win streak justify missed interest", () => {
  const pairTimeline = { evidence_kind: "real", frames: [planning({ gold: 27, bench_units: [{ champion: "A", starLevel: 1 }, { champion: "A", starLevel: 1 }], board_units: [] })] }
  const result = analyzeTimelineWithTempoContext(pairTimeline)
  assert.equal(result.intentionalTempoDecisions[0].tempoAssessment.intent, "intentional_tempo")
  assert.equal(result.trueEconLeaks.length, 0)
  const streak = classifyEconIntent(planning({ gold: 44, bench_units: [], board_units: [], winStreak: 2 }), null, { reason: "unnecessary_interest_waste" })
  assert.equal(streak.intent, "intentional_tempo")
})

test("empty bench and no streak classify a 29g calm-stage miss as a true leak", () => {
  const result = analyzeTimelineWithTempoContext({ evidence_kind: "real", frames: [planning({ gold: 29, bench_units: [], board_units: [] })] })
  assert.equal(result.trueEconLeaks.length, 1)
  assert.equal(result.trueEconLeaks[0].tempoAssessment.reason, "no_tempo_justification")
  assert.equal(result.adjustedLeaksByType.econ_interest_leak, 1)
})

test("null champions do not create pairs and missing context stays unresolved", () => {
  const result = analyzeTimelineWithTempoContext({ evidence_kind: "synthetic", frames: [planning({ gold: 29, bench_units: [{ champion: null }, { champion: null }], board_units: [] })] })
  assert.equal(result.trueEconLeaks[0].tempoAssessment.pairCount, 0)
  const missing = analyzeTimelineWithTempoContext({ evidence_kind: "unknown", frames: [planning({ gold: 29 })] })
  assert.equal(missing.unresolvedEconDecisions[0].tempoAssessment.intent, "unknown")
})

test("preserves evidence kind, unknown policy, and non-economy profiler leaks", () => {
  for (const evidence_kind of ["real", "synthetic", "unknown"]) {
    const result = analyzeTimelineWithTempoContext({ evidence_kind, frames: [
      planning({ gold: 29, bench_units: [], board_units: [], item_bench: [] }),
      planning({ gold: 29, bench_units: [], board_units: [], item_bench: [] }),
    ] })
    assert.equal(result.evidence_kind, evidence_kind)
    assert.equal(result.unknownPolicy, "unknown != 0")
    assert.ok(result.leakInstances.some((instance) => instance.type === "unslammed_components_leak") === false)
    assert.equal(result.rawLeaksByType.econ_interest_leak, 2)
    assert.equal(result.skippedDueToUnknownCount, 0)
  }
  const other = analyzeTimelineWithTempoContext({ evidence_kind: "real", frames: [
    { phase: "combat", gold: 40, hp: 20, stage: "4-1", item_bench: [{ component: true }, { component: true }, { component: true }, { component: true }], view_mode: "board" },
    { phase: "combat", gold: 40, hp: 19, stage: "4-2", item_bench: [{ component: true }, { component: true }, { component: true }, { component: true }], view_mode: "board" },
  ] })
  assert.ok(other.leakInstances.some((instance) => instance.type === "unslammed_components_leak"))
})

test("audit regressions: partial board/bench stays unknown, null context is safe, upgrade merge triggers tempo", () => {
  const partialBoard = analyzeTimelineWithTempoContext({ evidence_kind: "real", frames: [planning({ gold: 29, bench_units: [] })] })
  assert.equal(partialBoard.unresolvedEconDecisions.length, 1)

  const upgradeMerge = classifyEconIntent(
    planning({ gold: 27, bench_units: [{ champion: "Ahri", starLevel: 2 }], board_units: [] }),
    planning({ gold: 30, bench_units: [{ champion: "Ahri", starLevel: 1 }, { champion: "Ahri", starLevel: 1 }], board_units: [] }),
    null,
  )
  assert.equal(upgradeMerge.intent, "intentional_tempo")
  assert.equal(upgradeMerge.reason, "affordable_upgrade")
})
