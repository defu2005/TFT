import { createBeliefState, updateBeliefState, assessDecisionSensitivity } from "./beliefState.js"
import { decide } from "./decide.js"
import { VALID_EVIDENCE_KINDS, validateMetaPriors, scoreLineWithPriors } from "../replay/metaPriors.js"

export const ADVISORY_SCHEMA = "tft.coach.advisory.v1"
export { VALID_EVIDENCE_KINDS }

function assertValidEvidenceKind(kind, label = "evidence_kind") {
  if (!VALID_EVIDENCE_KINDS.includes(kind)) {
    throw new TypeError(`${label} must be one of: ${VALID_EVIDENCE_KINDS.join(", ")}`)
  }
}

/**
 * Create an immutable read-only coaching session uniting belief state, sensitivity gating,
 * and optional patch meta priors while enforcing evidence_kind isolation.
 */
export function createAdvisorySession({
  priors = null,
  rules = null,
  profile = null,
  maxStalenessMs = 30000,
  evidence_kind = "unknown",
} = {}) {
  assertValidEvidenceKind(evidence_kind)
  if (!Number.isFinite(maxStalenessMs) || maxStalenessMs < 0) {
    throw new TypeError("maxStalenessMs must be a non-negative finite number")
  }

  let validatedPriors = null
  if (priors != null) {
    validatedPriors = priors?.valid === true && priors?.normalized ? priors : validateMetaPriors(priors)
    if (!validatedPriors.valid) {
      throw new TypeError(`invalid metaPriors: ${(validatedPriors.errors || []).join("; ")}`)
    }
    const priorsKind = validatedPriors.normalized?.evidence_kind ?? "unknown"
    if ((evidence_kind === "real" && priorsKind === "synthetic") || (evidence_kind === "synthetic" && priorsKind === "real")) {
      throw new TypeError(`${evidence_kind} advisory session cannot use ${priorsKind} metaPriors`)
    }
  }

  return Object.freeze({
    belief: createBeliefState(),
    priors: validatedPriors,
    rules,
    profile,
    maxStalenessMs,
    evidence_kind,
    stepCount: 0,
  })
}

/**
 * Advance a coaching session by one observation tick without mutating prior session state.
 */
export function stepAdvisorySession(session, observation, context = {}, nowMs = Date.now()) {
  if (!session || typeof session !== "object" || !session.belief) {
    throw new TypeError("session must be a valid advisory session created by createAdvisorySession")
  }
  assertValidEvidenceKind(session.evidence_kind, "session.evidence_kind")

  const ctx = context && typeof context === "object" ? context : {}
  const timestampMs = Number.isFinite(nowMs) ? nowMs : Date.now()
  if (ctx.maxStalenessMs !== undefined && (!Number.isFinite(ctx.maxStalenessMs) || ctx.maxStalenessMs < 0)) {
    throw new TypeError("context.maxStalenessMs must be a non-negative finite number")
  }
  const activePriorsKind = session.priors?.valid ? session.priors.normalized?.evidence_kind ?? "unknown" : null
  if (ctx.evidence_kind !== undefined) {
    assertValidEvidenceKind(ctx.evidence_kind, "context.evidence_kind")
    if ((session.evidence_kind === "real" && ctx.evidence_kind === "synthetic") || (session.evidence_kind === "synthetic" && ctx.evidence_kind === "real")) {
      throw new TypeError(`${session.evidence_kind} advisory session cannot ingest ${ctx.evidence_kind} context`)
    }
    if ((activePriorsKind === "real" && ctx.evidence_kind === "synthetic") || (activePriorsKind === "synthetic" && ctx.evidence_kind === "real")) {
      throw new TypeError(`${activePriorsKind} metaPriors cannot mix with ${ctx.evidence_kind} context`)
    }
  }

  const nextBelief = updateBeliefState(session.belief, observation, timestampMs)
  const decisionCtx = {
    maxStalenessMs: ctx.maxStalenessMs ?? session.maxStalenessMs,
    ...(Object.hasOwn(ctx, "target") ? { target: ctx.target } : {}),
    ...(Object.hasOwn(ctx, "freeRolls") ? { freeRolls: ctx.freeRolls } : {}),
    ...(Object.hasOwn(ctx, "rules") ? { rules: ctx.rules } : {}),
    ...(Object.hasOwn(ctx, "useStaleFallbackForBounds") ? { useStaleFallbackForBounds: ctx.useStaleFallbackForBounds } : {}),
  }

  const sensitivity = assessDecisionSensitivity(
    nextBelief,
    decisionCtx,
    decide,
    ctx.rules ?? session.rules,
    ctx.profile ?? session.profile,
  )

  const activePriors = session.priors?.valid ? session.priors : null
  const priorsEvidenceKind = activePriors ? activePriors.normalized?.evidence_kind ?? "unknown" : null
  let lineEvaluation = []
  if (activePriors && Array.isArray(ctx.candidateLines)) {
    const scored = ctx.candidateLines.map((rawLine, order) => {
      const line = rawLine && typeof rawLine === "object" ? rawLine : { lineId: rawLine }
      const evalResult = scoreLineWithPriors(line, activePriors, line.contestedCounts)
      return {
        order,
        score: typeof evalResult.metaScore === "number" && Number.isFinite(evalResult.metaScore) ? evalResult.metaScore : null,
        item: Object.freeze({ ...line, ...evalResult }),
      }
    })
    scored.sort((a, b) => {
      if (a.score === null && b.score !== null) return 1
      if (a.score !== null && b.score === null) return -1
      if (a.score === null && b.score === null) return a.order - b.order
      return b.score - a.score || a.order - b.order
    })
    lineEvaluation = Object.freeze(scored.map(entry => entry.item))
  } else {
    lineEvaluation = Object.freeze([])
  }

  const priorStep = Number.isInteger(session.stepCount) && session.stepCount >= 0 ? session.stepCount : 0
  const nextSession = Object.freeze({
    ...session,
    belief: nextBelief,
    stepCount: priorStep + 1,
  })

  return Object.freeze({
    session: nextSession,
    advisory: Object.freeze({
      schema: ADVISORY_SCHEMA,
      unknownPolicy: "unknown != 0",
      evidence_kind: nextSession.evidence_kind,
      priorsEvidenceKind,
      step: nextSession.stepCount,
      decision: sensitivity.baseDecision,
      actionSensitive: sensitivity.actionSensitive,
      confidence: sensitivity.confidence,
      blockingMissingFields: sensitivity.blockingMissingFields,
      nonBlockingMissingFields: sensitivity.nonBlockingMissingFields,
      promptUserHint: sensitivity.promptUserHint,
      scenariosEvaluated: sensitivity.scenariosEvaluated,
      lineEvaluation,
      updatedAtMs: timestampMs,
    }),
  })
}
