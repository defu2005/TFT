import { analyzeMatchTimeline } from "./weaknessProfiler.js"

export const TEMPO_WEAKNESS_SCHEMA = "tft.coach.tempo_weakness.v1"
export const VALID_EVIDENCE_KINDS = Object.freeze(["real", "synthetic", "unknown"])

const finite = (value) => typeof value === "number" && Number.isFinite(value)
const get = (obj, ...keys) => {
  for (const key of keys) if (obj?.[key] !== undefined && obj[key] !== null) return obj[key]
  return null
}
const normEvidence = (value) => (VALID_EVIDENCE_KINDS.includes(value) ? value : "unknown")
const frameKey = (frame, index) => String(get(frame, "frameId", "frame_id", "id", "global_idx") ?? index)
const unitName = (unit) => get(unit, "champion", "name", "unit")
const unitStars = (unit) => get(unit, "starLevel", "star_level", "stars", "star")
const unitCost = (unit) => get(unit, "cost", "goldCost", "gold_cost")
const units = (frame, ...keys) => {
  const value = get(frame, ...keys)
  return Array.isArray(value) ? value : null
}

function heldPairCount(frame) {
  const bench = units(frame, "bench_units", "bench")
  const board = units(frame, "board_units", "board")
  const counts = new Map()
  const ones = new Map()
  let unknownUnits = 0

  for (const unit of [...(bench ?? []), ...(board ?? [])]) {
    if (!unit || typeof unit !== "object") continue
    const name = unitName(unit)
    if (name == null || String(name).trim() === "") {
      unknownUnits++
      continue
    }
    const key = String(name).trim()
    counts.set(key, (counts.get(key) ?? 0) + 1)
    if (unitStars(unit) === 1) ones.set(key, (ones.get(key) ?? 0) + 1)
  }

  let pairs = 0
  for (const name of counts.keys()) {
    const oneStars = ones.get(name) ?? 0
    const benchNames = (bench ?? []).filter((u) => u && unitName(u) != null && String(unitName(u)).trim() === name).length
    pairs += Math.max(Math.floor(oneStars / 2), Math.floor(benchNames / 2))
  }
  return { pairCount: pairs, unknownUnits, confirmed: bench !== null && board !== null }
}

function hasAffordableUpgrade(frame, prevFrame, gold) {
  const shop = units(frame, "shop_slots", "shop")
  if (shop?.some((slot) => {
    const name = unitName(slot)
    const cost = unitCost(slot)
    return name != null && String(name).trim() !== "" && finite(unitStars(slot)) && unitStars(slot) >= 2 && finite(cost) && cost <= gold
  })) return true

  const bench = units(frame, "bench_units", "bench")
  const prevBench = units(prevFrame, "bench_units", "bench")
  if (bench && prevBench) {
    const prevTwoStars = prevBench.filter((u) => u && finite(unitStars(u)) && unitStars(u) >= 2).length
    const curTwoStars = bench.filter((u) => u && finite(unitStars(u)) && unitStars(u) >= 2).length
    if (curTwoStars > prevTwoStars) return true
  }

  const prevShop = units(prevFrame, "shop_slots", "shop")
  if (shop && prevShop && bench && prevBench) {
    const prevByName = new Set(prevShop.map(unitName).filter((n) => n != null && String(n).trim() !== "").map((n) => String(n).trim()))
    const curShopNames = new Set(shop.map(unitName).filter((n) => n != null && String(n).trim() !== "").map((n) => String(n).trim()))
    const boughtChamp = [...prevByName].some((name) => !curShopNames.has(name))
    const prevNonNull = prevBench.filter((u) => u != null).length
    const curNonNull = bench.filter((u) => u != null).length
    if (boughtChamp && curNonNull !== prevNonNull) return true
  }
  return false
}

/** Classify whether a missed interest threshold is justified by tempo context. */
export function classifyEconIntent(frame, prevFrame = null, context = {}) {
  const ctx = context && typeof context === "object" ? context : {}
  const gold = get(frame, "gold", "currentGold")
  if (!finite(gold) || gold < 0) {
    return { intent: "unknown", reason: "insufficient_context", confidence: 0 }
  }

  const { pairCount, unknownUnits, confirmed } = heldPairCount(frame)
  const rawStreak = get(frame, "winStreak", "win_streak")
  const streakKnown = finite(rawStreak)
  const streak = streakKnown ? rawStreak : null
  const levelUpSoon = get(frame, "levelUpSoon", "level_up_soon") === true
  const upgradeHeld = hasAffordableUpgrade(frame, prevFrame, gold)
  const hasHint = ctx.tempoHint === true || streakKnown || levelUpSoon || upgradeHeld
  if (!confirmed && !hasHint) {
    return { intent: "unknown", reason: "insufficient_context", confidence: 0 }
  }

  const pct = gold % 10
  const profilerReason = ctx.reason ?? ctx.instance?.reason
  const missedInterest = (pct >= 6 && pct <= 9.999999)
    || profilerReason === "unnecessary_interest_waste"
    || profilerReason === "one_below_interest_bracket"
  if (!missedInterest) {
    return { intent: "unknown", reason: "insufficient_context", confidence: 0 }
  }

  const nearLevel = levelUpSoon || ctx.nearLevel === true || get(frame, "xpToLevel", "xp_to_level") === 1
  if (pairCount > 0 || (streak !== null && streak >= 2) || upgradeHeld || levelUpSoon) {
    return {
      intent: "intentional_tempo",
      reason: pairCount > 0
        ? "holding_upgrade_pairs"
        : streak !== null && streak >= 2
          ? "win_streak_tempo"
          : upgradeHeld
            ? "affordable_upgrade"
            : "leveling_tempo",
      pairCount,
      unknownUnits,
      winStreak: streak,
      confidence: 0.85,
    }
  }

  if (confirmed && pairCount === 0 && (streak === null || streak < 2) && !nearLevel) {
    return {
      intent: "true_econ_leak",
      reason: "no_tempo_justification",
      pairCount: 0,
      unknownUnits,
      winStreak: streak,
      confidence: 0.9,
    }
  }
  return { intent: "unknown", reason: "insufficient_context", confidence: 0 }
}

function resolveFrameIndex(frames, instance) {
  const byId = frames.findIndex((frame, i) => frameKey(frame, i) === String(instance?.frameId))
  if (byId >= 0) return byId
  if (Number.isInteger(instance?.index) && instance.index >= 0 && instance.index < frames.length) {
    return instance.index
  }
  return -1
}

/** Annotate econ leaks with tempo intent while preserving evidence separation and chronology. */
export function analyzeTimelineWithTempoContext(timeline, options = {}) {
  const profile = analyzeMatchTimeline(timeline, options)
  const evidenceKind = normEvidence(profile?.evidence_kind ?? timeline?.evidence_kind ?? timeline?.evidenceKind)
  const frames = Array.isArray(timeline?.frames) ? timeline.frames : Array.isArray(timeline?.timeline) ? timeline.timeline : []
  const leakList = Array.isArray(profile?.leakInstances) ? profile.leakInstances : []

  const annotatedInstances = leakList.map((instance) => {
    if (instance?.type !== "econ_interest_leak") return instance
    const index = resolveFrameIndex(frames, instance)
    if (index < 0) {
      return {
        ...instance,
        evidence_kind: evidenceKind,
        tempoAssessment: { intent: "unknown", reason: "frame_not_found", confidence: 0 },
      }
    }
    return {
      ...instance,
      evidence_kind: evidenceKind,
      tempoAssessment: classifyEconIntent(frames[index], frames[index - 1] ?? null, { instance, reason: instance.reason }),
    }
  })

  const annotatedEcon = annotatedInstances.filter((instance) => instance?.type === "econ_interest_leak")
  const trueEconLeaks = annotatedEcon.filter((instance) => instance.tempoAssessment?.intent === "true_econ_leak")
  const intentionalTempoDecisions = annotatedEcon.filter((instance) => instance.tempoAssessment?.intent === "intentional_tempo")
  const unresolvedEconDecisions = annotatedEcon.filter((instance) => instance.tempoAssessment?.intent === "unknown")
  const rawLeaksByType = { ...(profile?.leaksByType ?? {}) }
  const adjustedLeaksByType = { ...rawLeaksByType, econ_interest_leak: trueEconLeaks.length }

  return {
    ...profile,
    schema: TEMPO_WEAKNESS_SCHEMA,
    evidence_kind: evidenceKind,
    unknownPolicy: "unknown != 0",
    rawLeaksByType,
    adjustedLeaksByType,
    leakInstances: annotatedInstances,
    trueEconLeaks,
    intentionalTempoDecisions,
    unresolvedEconDecisions,
  }
}
