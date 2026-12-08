export const WEAKNESS_PROFILE_SCHEMA = "tft.coach.weakness_profile.v1"

const LEAK_TYPES = [
  "econ_interest_leak",
  "unslammed_components_leak",
  "late_rolldown_panic",
  "contested_tunnel_vision",
  "scouting_blindspot",
]
const VALID_EVIDENCE_KINDS = ["real", "synthetic", "unknown"]

const finite = (v) => typeof v === "number" && Number.isFinite(v)
const get = (obj, ...keys) => {
  for (const key of keys) {
    if (obj?.[key] !== undefined && obj[key] !== null) return obj[key]
  }
  return null
}
const normEvidence = (v) => (VALID_EVIDENCE_KINDS.includes(v) ? v : "unknown")
const isUnknown = (v) => {
  if (v === null || v === undefined) return true
  if (typeof v === "number") return !Number.isFinite(v)
  if (typeof v === "string") {
    const s = v.trim().toLowerCase()
    return s === "" || s === "unknown" || s === "n/a" || s === "na"
  }
  return false
}
const isMissingNum = (v) => !finite(v)

const stageNum = (stage) => {
  if (finite(stage)) return stage
  if (typeof stage !== "string") return null
  const m = stage.trim().match(/^(\d+)[-.](\d+)$/)
  return m ? Number(m[1]) + Number(m[2]) / 10 : null
}

const phaseText = (f) => String(get(f, "combat_phase", "phase", "roundType", "round_type") ?? "").trim().toLowerCase()
const isCarousel = (f) => /carousel/.test(phaseText(f)) || get(f, "view_mode", "viewMode") === "carousel"
const isShopPlanning = (f) =>
  !isCarousel(f) && (/planning|pve|prep/i.test(phaseText(f)) || get(f, "isPlanning", "planning") === true)
const isCombat = (f) => !isCarousel(f) && (/combat/i.test(phaseText(f)) || get(f, "isCombat", "combat") === true)

const frameTime = (f) =>
  finite(f?.timestampMs) ? f.timestampMs
    : finite(f?.ptsMs) ? f.ptsMs
    : finite(f?.timeMs) ? f.timeMs
    : finite(f?.t_sec) ? f.t_sec * 1000
    : finite(f?.timestamp) ? f.timestamp * 1000
    : null

const frameKey = (f, i) => String(get(f, "frameId", "frame_id", "id", "global_idx") ?? i)

function extract(timeline) {
  const frames = Array.isArray(timeline?.frames)
    ? timeline.frames
    : Array.isArray(timeline?.timeline)
      ? timeline.timeline
      : []
  const events = Array.isArray(timeline?.events) ? timeline.events : []
  const isActive = timeline?.schema === "tft.vod.active_learning.v2"
  return { frames, events, isActive }
}

/** Analyze one match timeline or active-learning v2 segment for tactical leaks. */
export function analyzeMatchTimeline(timeline, options = {}) {
  const { frames, events, isActive } = extract(timeline)
  const leaks = []
  let skippedDueToUnknownCount = 0
  const add = (type, frame, index, detail = {}) =>
    leaks.push({ type, frameId: frameKey(frame, index), timestampMs: frameTime(frame), ...detail })

  let previousHp = null
  let previousBenchActive = false
  const minComponents = finite(options.minComponentsOnBench) ? options.minComponentsOnBench : 4
  const urgentHp = finite(options.urgentHp) ? options.urgentHp : 25
  const lowHitOddsThreshold = finite(options.lowHitOddsThreshold) ? options.lowHitOddsThreshold : 0.2

  for (let i = 0; i < frames.length; i++) {
    const f = frames[i] ?? {}
    const gold = get(f, "gold", "currentGold")
    const hp = get(f, "hp", "health")
    const stage = stageNum(get(f, "stage", "currentStage"))
    const rolling = get(f, "rolling", "isRolling") === true || get(f, "action", "decision") === "roll"
    const spent = get(f, "goldSpent", "spentGold")
    const died = get(f, "alive") === false || (finite(hp) && hp <= 0)

    if (isShopPlanning(f)) {
      if (isMissingNum(gold)) {
        skippedDueToUnknownCount++
      } else if (gold >= 18 && gold < 50 && gold % 10 === 9) {
        add("econ_interest_leak", f, i, { reason: "one_below_interest_bracket", gold })
      } else if (!isMissingNum(hp) && finite(stage) && stage >= 2 && stage < 4 && !rolling && gold % 10 >= 1 && hp > 40) {
        add("econ_interest_leak", f, i, { reason: "unnecessary_interest_waste", gold })
      }
    }

    if (isMissingNum(hp) || stage === null) {
      skippedDueToUnknownCount++
    }

    const bench = get(f, "item_bench", "itemBench")
    if (!Array.isArray(bench)) {
      skippedDueToUnknownCount++
      previousBenchActive = false
    } else {
      const count = bench.filter((item) =>
        typeof item === "string"
          ? item.trim() !== "" && item.trim().toLowerCase() !== "unknown"
          : item?.component === true || item?.isComponent === true || item?.kind === "component" || item?.type === "component"
      ).length
      const hpDropping = finite(hp) && finite(previousHp) && hp < previousHp
      const activeCombat = !isCarousel(f) && (hpDropping || (finite(stage) && stage >= 3.1))
      const benchActive = count >= minComponents && activeCombat
      if (benchActive && previousBenchActive) {
        add("unslammed_components_leak", f, i, { componentCount: count })
      }
      previousBenchActive = benchActive
    }
    if (finite(hp)) previousHp = hp

    if (isCombat(f) || isShopPlanning(f)) {
      if (isMissingNum(hp) || isMissingNum(gold)) {
        skippedDueToUnknownCount++
      } else if (hp <= urgentHp && gold >= 30 && !died && !(finite(spent) && spent > 0)) {
        add("late_rolldown_panic", f, i, { hp, gold })
      }
    }

    const contested = get(f, "contestedInfo", "contestedCounts") ?? timeline?.opponentContested
    const buys = get(f, "buyingTargetCarry", "buyingContestedCarry", "buyTarget", "keepsBuying") === true
      || get(f, "action") === "buy"
    const hitOdds = get(f, "hitOdds", "hitOddsRate")
    const pivotValue = get(f, "pivotSignal", "pivoted")
    const pivot = pivotValue === true
    const copies = get(contested, "minTotalCopies", "heldByAliveOpponents", "knownCopies")
    if (buys) {
      if (contested == null || isMissingNum(copies) || isMissingNum(hitOdds) || isUnknown(pivotValue)) {
        skippedDueToUnknownCount++
      } else if (copies >= 6 && hitOdds < lowHitOddsThreshold && !pivot) {
        add("contested_tunnel_vision", f, i, { copies, hitOdds })
      }
    }
  }

  const scoutEvent = (e) => /scout/i.test(String(get(e, "type", "event", "name") ?? ""))
  const scoutIndexes = new Set()
  for (const e of events) {
    if (!scoutEvent(e)) continue
    const ix = get(e, "frameIndex", "frame_index")
    if (Number.isInteger(ix)) {
      scoutIndexes.add(ix)
    } else if (get(e, "frameId", "frame_id") != null) {
      const targetId = String(get(e, "frameId", "frame_id"))
      const found = frames.findIndex((f, idx) => frameKey(f, idx) === targetId)
      if (found >= 0) scoutIndexes.add(found)
    } else {
      const eventTime = frameTime(e)
      if (eventTime !== null) {
        const found = frames.findIndex((f) => frameTime(f) !== null && frameTime(f) >= eventTime)
        if (found >= 0) scoutIndexes.add(found)
      }
    }
  }

  const windowFrames = finite(options.scoutingWindowFrames) ? options.scoutingWindowFrames : 6
  const windowMs = finite(options.scoutingWindowMs) ? options.scoutingWindowMs : 25000
  let start = null
  for (let i = 0; i < frames.length; i++) {
    const f = frames[i] ?? {}
    const stage = stageNum(get(f, "stage", "currentStage"))
    if (stage === null) {
      skippedDueToUnknownCount++
      start = null
      continue
    }
    if (stage < 3.1 || isCarousel(f)) {
      start = null
      continue
    }
    const viewMode = get(f, "view_mode", "viewMode")
    if (viewMode === "scouting" || get(f, "scouting") === true || scoutIndexes.has(i)) {
      start = null
      continue
    }
    if (isUnknown(viewMode)) {
      skippedDueToUnknownCount++
      start = null
      continue
    }
    if (start === null) start = i
    const count = i - start + 1
    const a = frameTime(frames[start])
    const b = frameTime(f)
    if (count >= windowFrames || (a !== null && b !== null && b - a >= windowMs)) {
      add("scouting_blindspot", frames[start], start, {
        windowFrames: count,
        durationMs: a !== null && b !== null ? b - a : null,
      })
      start = i + 1
    }
  }

  const leaksByType = Object.fromEntries(LEAK_TYPES.map((type) => [type, leaks.filter((x) => x.type === type).length]))
  const strengths = []
  if (leaksByType.econ_interest_leak === 0) strengths.push("interest_management")
  if (leaksByType.scouting_blindspot === 0) strengths.push("scouting_consistency")
  const recommendations = LEAK_TYPES
    .filter((type) => leaksByType[type] > 0)
    .map((type) => ({ type, priority: leaksByType[type], focus: type.replaceAll("_", " ") }))

  return {
    schema: WEAKNESS_PROFILE_SCHEMA,
    matchId: timeline?.matchId ?? timeline?.match_id ?? null,
    evidence_kind: normEvidence(timeline?.evidence_kind ?? timeline?.evidenceKind),
    unknownPolicy: "unknown != 0",
    framesAnalyzed: frames.length,
    skippedDueToUnknownCount,
    leaksByType,
    leakInstances: leaks,
    strengths,
    recommendations,
    ...(isActive ? { sourceSchema: timeline.schema } : {}),
  }
}

function summarizeGroup(matches) {
  const leaksByType = Object.fromEntries(
    LEAK_TYPES.map((type) => [type, matches.reduce((sum, m) => sum + m.leaksByType[type], 0)])
  )
  const framesAnalyzed = matches.reduce((sum, m) => sum + m.framesAnalyzed, 0)
  const totalLeaks = Object.values(leaksByType).reduce((sum, value) => sum + value, 0)
  const topLeaks = Object.entries(leaksByType)
    .map(([type, count]) => ({
      type,
      count,
      ratePer100Frames: framesAnalyzed ? (count * 100) / framesAnalyzed : null,
    }))
    .filter((x) => x.count > 0)
    .sort((a, b) => b.count - a.count || a.type.localeCompare(b.type))
  return {
    matches: matches.length,
    framesAnalyzed,
    leaksByType,
    topLeaks,
    leakRatePer100Frames: framesAnalyzed === 0 ? null : (totalLeaks * 100) / framesAnalyzed,
  }
}

/**
 * Aggregate multiple match timelines into a player weakness profile.
 * Strictly separates real TFT match evidence from synthetic/unknown matches unless
 * allowMixedEvidence is explicitly enabled.
 */
export function buildWeaknessProfile(timelines, options = {}) {
  const list = Array.isArray(timelines) ? timelines : [timelines]
  const matches = list.map((timeline) => analyzeMatchTimeline(timeline, options))
  const evidenceKindsSeen = [...new Set(matches.map((m) => m.evidence_kind))].sort()
  const countsByEvidenceKind = Object.fromEntries(
    VALID_EVIDENCE_KINDS.map((kind) => [kind, summarizeGroup(matches.filter((m) => m.evidence_kind === kind))])
  )

  const hasReal = evidenceKindsSeen.includes("real")
  const allowMixed = options.allowMixedEvidence === true
  const warnings = []
  if (evidenceKindsSeen.length > 1) {
    warnings.push("Mixed evidence kinds present; real metrics are kept separate from synthetic/unknown.")
  }

  let primaryKind = "mixed"
  let primaryMatches = matches
  if (options.evidenceKindFilter && VALID_EVIDENCE_KINDS.includes(options.evidenceKindFilter)) {
    primaryKind = options.evidenceKindFilter
    primaryMatches = matches.filter((m) => m.evidence_kind === primaryKind)
  } else if (!allowMixed && hasReal) {
    primaryKind = "real"
    primaryMatches = matches.filter((m) => m.evidence_kind === "real")
  } else if (evidenceKindsSeen.length === 1) {
    primaryKind = evidenceKindsSeen[0]
  }

  const primarySummary = summarizeGroup(primaryMatches)
  const coachingFocus = primarySummary.topLeaks.map((leak, index) => ({
    priority: index + 1,
    type: leak.type,
    count: leak.count,
    evidence_kind: primaryKind,
    action: `Practice ${leak.type.replaceAll("_", " ")} decisions.`,
  }))

  return {
    schema: WEAKNESS_PROFILE_SCHEMA,
    unknownPolicy: "unknown != 0",
    matchesAnalyzed: matches.length,
    primaryEvidenceKind: primaryKind,
    evidenceKindsSeen,
    countsByEvidenceKind,
    framesAnalyzed: primarySummary.framesAnalyzed,
    skippedDueToUnknownCount: matches.reduce((sum, m) => sum + m.skippedDueToUnknownCount, 0),
    leaksByType: primarySummary.leaksByType,
    topLeaks: primarySummary.topLeaks,
    leakRatePer100Frames: primarySummary.leakRatePer100Frames,
    warnings,
    coachingFocus,
    matches,
  }
}
