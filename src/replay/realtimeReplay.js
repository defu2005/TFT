import { setTimeout as delay } from "node:timers/promises"
import { buildProfile } from "../data/profileFile.js"
import { BUY_XP_COST, REROLL_COST, XP_PER_PURCHASE } from "../data/profile.js"
import { actionName, decide } from "../engine/decide.js"

const VISUAL_CHANGES = new Set([
  "buy", "sell", "reroll", "buy_xp", "level_up", "upgrade", "move", "equip", "craft",
  "scout_start", "scout_end", "round_change", "augment_reveal", "augment_reroll",
  "augment_selection", "combat_start", "combat_result", "ui_change",
])

const integer = (value, min = 0) => Number.isSafeInteger(value) && value >= min
const positive = value => Number.isFinite(value) && value > 0

function prepareConfig(config) {
  const base = config.profile?.base
  if (config.set !== "19" || config.profile?.set !== config.set ||
      ![base?.shopOdds, base?.poolCopies, base?.champsPerCost].every(Array.isArray) ||
      !config.profile.patches?.some(patch => patch.version === config.patch)) {
    throw Error("provide complete Set 19 profile tables and an explicit matching patch")
  }
  const profile = buildProfile(config.profile, config.patch)
  const priorities = config.priorities ?? {}
  if (Object.values(priorities).some(value => !positive(value))) throw Error("priorities must be positive")
  const { levelUpReserveGold } = config
  if (levelUpReserveGold !== undefined && !integer(levelUpReserveGold)) {
    throw Error("levelUpReserveGold must be a non-negative safe integer")
  }
  const xpThresholdsByLevel = config.xpThresholdsByLevel ?? {}
  if (!xpThresholdsByLevel || typeof xpThresholdsByLevel !== "object" || Array.isArray(xpThresholdsByLevel) ||
      Object.entries(xpThresholdsByLevel).some(([level, xp]) => !/^\d+$/.test(level) ||
        !integer(Number(level), 1) || !integer(xp, 1))) {
    throw Error("xpThresholdsByLevel must map positive player levels to positive XP thresholds")
  }
  return { profile, priorities, levelUpReserveGold, xpThresholdsByLevel }
}

function prepare(input, config) {
  if (input.schema_version !== "tft.vod.input.v1" ||
      !["vod", "synthetic"].includes(input.data_kind) || config.dataKind !== input.data_kind ||
      config.set !== "19" || typeof config.patch !== "string" || config.profile?.set !== config.set) {
    throw Error("expected Set 19 VOD input and a matching replay configuration")
  }
  const { time_base, first_pts, core, frame_count } = input.source
  if (!time_base?.every(value => integer(value, 1)) || time_base.length !== 2 ||
      !Number.isSafeInteger(first_pts) || !integer(frame_count, 1) ||
      !integer(core?.start_frame) || !integer(core?.end_frame_exclusive) ||
      core.start_frame >= core.end_frame_exclusive || core.end_frame_exclusive > frame_count) {
    throw Error("invalid VOD clock or core")
  }
  const settings = prepareConfig(config)
  const evidence = new Map()
  for (const item of input.evidence) {
    if (evidence.has(item.id)) throw Error(`duplicate evidence ID: ${item.id}`)
    evidence.set(item.id, item)
  }
  const time = pts => ((pts - first_pts) * time_base[0] / time_base[1]) * 1000
  const frames = new Map()
  function point(at) {
    if (!integer(at?.frame) || at.frame < core.start_frame || at.frame >= core.end_frame_exclusive ||
        !Number.isSafeInteger(at.pts) || at.pts < first_pts) throw Error("replay point outside core or invalid PTS")
    if (frames.has(at.frame) && frames.get(at.frame) !== at.pts) throw Error("conflicting PTS at frame")
    frames.set(at.frame, at.pts)
    return at
  }
  const snapshotIds = new Set()
  const snapshotFrames = new Set()
  const timeline = input.snapshots.map(snapshot => {
    const at = point(snapshot.at)
    if (snapshotIds.has(snapshot.id) || snapshotFrames.has(at.frame)) throw Error("duplicate snapshot")
    snapshotIds.add(snapshot.id)
    snapshotFrames.add(at.frame)
    return { at, snapshot }
  })
  for (const event of input.events) {
    if (event.status !== "observed" || !VISUAL_CHANGES.has(event.type) || event.timing.kind !== "first_visible") continue
    const at = point(event.timing.at)
    if (event.evidence_ids.some(id => sameFrame(evidence.get(id), at))) timeline.push({ at, event })
  }
  timeline.sort((a, b) => a.at.frame - b.at.frame || Number(Boolean(b.event)) - Number(Boolean(a.event)))
  let previous = null
  for (const [, pts] of [...frames].sort(([a], [b]) => a - b)) {
    if (previous !== null && pts <= previous) throw Error("PTS must increase in source frame order")
    previous = pts
  }
  return { ...settings, evidence, timeline, time }
}

function sameFrame(item, at) {
  return item?.kind === "frame" && item.at?.frame === at.frame && item.at.pts === at.pts
}

function completeRoster(reading, read, owner, isBench) {
  const roster = read(reading)
  if (roster?.enumeration !== "complete" || read(roster.owner_id) !== owner || !Array.isArray(roster.units)) return null
  const result = isBench ? Array(9).fill(null) : []
  for (const unit of roster.units) {
    const kind = read(unit.kind)
    if (!kind) return null
    if (kind !== "champion") {
      if (isBench) return null
      continue
    }
    const id = read(unit.identity)?.id
    const star = read(unit.stars)
    if (!integer(star, 1) || star > 3) return null
    const entry = { id: typeof id === "string" && id ? id : null, star }
    if (!isBench) result.push(entry)
    else {
      const position = read(unit.position)
      if (position?.zone !== "bench" || !integer(position.slot) || position.slot >= result.length ||
          result[position.slot] !== null) return null
      result[position.slot] = entry
    }
  }
  return result
}

function decideSnapshot(input, config, prepared, snapshot, pilot = null) {
  const { profile, priorities, evidence, levelUpReserveGold, xpThresholdsByLevel } = prepared
  const { at, self } = snapshot
  const proof = new Set()
  const read = (reading, meta = false) => {
    if (reading?.status !== "observed" || reading.value == null || !Array.isArray(reading.evidence_ids)) return null
    const accepted = reading.evidence_ids.filter(id => {
      const item = evidence.get(id)
      return sameFrame(item, at) || meta && (item?.kind === "reference" ||
        item?.kind === "frame" && item.at.frame <= at.frame && item.at.pts <= at.pts)
    })
    if (accepted.length === 0) return null
    for (const id of accepted) proof.add(id)
    return reading.value
  }
  const skip = reason => ({ type: "abstain", reason })
  if (read(input.match.set, true) !== config.set || read(input.match.patch, true) !== config.patch) return skip("patch_unconfirmed")
  if (!pilot && (read(snapshot.phase) !== "planning" || read(snapshot.view) !== "self")) return skip("not_self_planning")
  const gold = read(self.gold), level = read(self.level), hp = read(self.hp), stage = read(snapshot.stage)
  if (!integer(gold) || !integer(level, 1) || !profile.shopOdds[level] || !integer(hp) || !integer(stage, 1)) {
    return skip("economy_unobserved")
  }
  if (!Array.isArray(self.shop) || self.shop.length !== 5) return skip("shop_unobserved")
  const player = input.match.pov_player_id
  const board = player && completeRoster(self.board, read, player, false)
  const bench = player && completeRoster(self.bench, read, player, true)
  const roster = board && bench ? [...board, ...bench.filter(Boolean)] : null
  const identitiesComplete = roster?.every(unit => unit.id !== null)
  const singlePriority = Object.keys(priorities).length === 1
  const canBoundPurchase = roster && !identitiesComplete && bench.includes(null) && singlePriority
  let unclearTarget = false
  let completeShop = true
  const shop = self.shop.map(reading => {
    const slot = read(reading)
    if (slot?.kind === "empty") return null
    const id = read(slot?.identity)?.id
    if (slot?.kind !== "champion" || typeof id !== "string" || !id) {
      completeShop = false
      return null
    }
    const priority = Object.hasOwn(priorities, id) ? priorities[id] : 0
    const price = read(slot.price)
    const cost = read(slot.cost_tier)
    const completeOffer = integer(price) && integer(cost, 1) && cost <= profile.maxCost
    if (!completeOffer) completeShop = false
    // Count every unidentified unit as the target for the legality bound. The
    // engine still scores only identified copies and never uses this for roll.
    const canBuy = pilot?.purchaseBenchSlot != null || identitiesComplete || canBoundPurchase && roster.reduce((copies, unit) =>
      unit.id === null || unit.id === id ? copies + 3 ** (unit.star - 1) : copies, 0) < 9
    if (!completeOffer || !canBuy) {
      if (priority) unclearTarget = true
      return null
    }
    return { id, price, cost, priority }
  })
  if (unclearTarget) return skip("shop_target_unclear")
  const targets = config.rollContext ?? {}
  const candidate = pilot ? pilot.target : Object.hasOwn(targets, snapshot.id) ? targets[snapshot.id] : null
  const priority = candidate && Object.hasOwn(priorities, candidate.id) ? priorities[candidate.id] : 0
  const rollGoldCost = input.data_kind === "synthetic" && self.reroll_price === undefined
    ? REROLL_COST : read(self.reroll_price)
  const supportedRollPrice = rollGoldCost === 0 || rollGoldCost === REROLL_COST
  // A configured roll scenario can rely on observed bench capacity. It models
  // the supplied target and pool without inferring the rest of the lineup.
  const benchSpaceOnly = candidate?.rosterMode === "bench_space_only"
  const rollRosterReady = pilot ? (pilot.assumeBenchSpace || pilot.rollBenchSlot != null) && singlePriority
    : benchSpaceOnly ? singlePriority && bench?.includes(null)
      : candidate?.rosterMode === undefined && identitiesComplete
  const target = completeShop && rollRosterReady && supportedRollPrice && candidate?.mode === "ordinary" && priority &&
    integer(candidate.cost, 1) && candidate.cost <= profile.maxCost && integer(candidate.copiesLeft, 1) &&
    candidate.copiesLeft <= profile.poolCopies[candidate.cost] && integer(candidate.champsAtCost, 1) &&
    candidate.champsAtCost <= profile.champsPerCost[candidate.cost]
    ? { id: candidate.id, cost: candidate.cost, copiesLeft: candidate.copiesLeft,
        champsAtCost: candidate.champsAtCost, priority } : null
  const xp = read(self.xp)
  const safeXp = integer(xp?.current) && integer(xp?.needed, 1) && xp.current < xp.needed &&
    (xpThresholdsByLevel[level] === undefined || xp.needed === xpThresholdsByLevel[level]) &&
    (config.patch !== "19.1" || level !== 7 || xp.needed === 60)
  const xpInvalidReason = !xp ? "xp_unobserved"
    : !integer(xp.current) || !integer(xp.needed, 1) || xp.current >= xp.needed ? "xp_inconsistent"
      : xpThresholdsByLevel[level] !== undefined && xp.needed !== xpThresholdsByLevel[level] ? "xp_threshold_mismatch"
        : config.patch === "19.1" && level === 7 && xp.needed !== 60 ? "xp_threshold_mismatch" : null
  const xpRemaining = safeXp ? xp.needed - xp.current : null
  const xpPurchasesToLevel = safeXp ? Math.ceil(xpRemaining / XP_PER_PURCHASE) : null
  const goldToNextLevel = safeXp ? xpPurchasesToLevel * BUY_XP_COST : null
  const xpGoldRequired = pilot?.shopActionOnly ? null : levelUpReserveGold === undefined ? undefined
    : safeXp ? goldToNextLevel + levelUpReserveGold : null
  const trace = []
  const freeRolls = rollGoldCost === 0 ? 1 : 0
  const result = decide({ gold, level, hp, stage, shop, board, bench, target, xpGoldRequired, freeRolls }, {}, trace, undefined, profile)
  const action = actionName(result.action)
  const context = { type: "suggestion", action, evidenceIds: [...proof] }
  if (action === "buy") {
    const unit = shop[result.slot]
    if (pilot?.purchaseBenchSlot != null) {
      return { ...context, slot: result.slot + 1, unitId: unit.id, goldCost: unit.price,
        assumptions: { benchFreeSlot: pilot.purchaseBenchSlot, ownedCopies: "unresolved", view: "self", phase: "planning",
          patchSource: "configured_catalog" },
        reason: "observed_offer_and_bench_vacancy" }
    }
    return { ...context, slot: result.slot + 1, unitId: unit.id, goldCost: unit.price,
      reason: identitiesComplete ? "observed_shop_and_configured_line" : "purchase_legal_with_unidentified_units" }
  }
  if (action === "roll") {
    const { needs } = trace.find(item => item.action === "roll")
    const assumptions = { ordinaryShop: true, remainingCopies: target.copiesLeft, championsAtTier: target.champsAtCost }
    if (pilot) Object.assign(assumptions, {
      benchSpace: pilot.rollBenchSlot != null ? "observed" : "assumed",
      ...(pilot.rollBenchSlot != null && { benchFreeSlot: pilot.rollBenchSlot }),
      view: "self", phase: "planning", patchSource: "configured_catalog",
    })
    else if (benchSpaceOnly) assumptions.rosterMode = candidate.rosterMode
    return { ...context, goldCost: rollGoldCost, goldFloor: needs - rollGoldCost, targetId: target.id,
      assumptions,
      reason: "one_refresh_then_reassess" }
  }
  if (action === "xp") {
    if (!safeXp) return skip(xpInvalidReason ?? "xp_unconfirmed")
    const suggestion = { ...context, goldCost: BUY_XP_COST, xpRemaining, xpPurchasesToLevel,
      goldToNextLevel, goldAfterLevel: gold - goldToNextLevel, reason: "one_xp_purchase_then_reassess" }
    return levelUpReserveGold === undefined ? suggestion : { ...suggestion, levelUpReserveGold }
  }
  return skip("no_supported_action")
}

// XP pilot: the caller confirms that the selected clip is a self-view planning segment.
// Match/patch come from the pinned config; all economy fields remain frame-local HUD reads.
export function createHudXpDecider(config, { now = Date.now, maxAgeMs = 250 } = {}) {
  const settings = prepareConfig(config)
  if (config.dataKind !== "vod" || Object.keys(settings.priorities).length !== 0 ||
      Object.keys(config.rollContext ?? {}).length !== 0 || !positive(maxAgeMs)) {
    throw Error("HUD XP pilot requires a VOD configuration without buy or roll targets")
  }
  return hud => {
    const at = { frame: hud.frame, pts: hud.pts }
    const context = { at, mediaTimeMs: hud.mediaTimeMs, snapshotId: `hud-${at.frame}` }
    const abstain = reason => ({ ...context, type: "abstain", reason, validUntilMediaMs: null })
    if (hud.set !== 19 || hud.patch !== config.patch) return abstain("patch_unconfirmed")
    if (!hud.hudDetected || !integer(at.frame) || !Number.isSafeInteger(at.pts) ||
        !Number.isFinite(hud.mediaTimeMs) || !Number.isFinite(hud.scheduledAtMs) ||
        !integer(hud.round, 1) || hud.round > 7 || !integer(hud.stage, 1) ||
        !integer(hud.gold) || !integer(hud.level, 1) || !integer(hud.hp) || !Array.isArray(hud.shopSlots)) {
      return abstain("hud_unobserved")
    }
    const xp = hud.xp
    if (!xp || !integer(xp.current) || !integer(xp.needed, 1) || xp.current >= xp.needed) {
      return abstain(xp ? "xp_inconsistent" : "xp_unobserved")
    }
    const expected = settings.xpThresholdsByLevel[hud.level]
    if ((expected !== undefined && xp.needed !== expected) ||
        config.patch === "19.1" && hud.level === 7 && xp.needed !== 60) {
      return abstain("xp_threshold_mismatch")
    }
    const xpRemaining = xp.needed - xp.current
    const xpPurchasesToLevel = Math.ceil(xpRemaining / XP_PER_PURCHASE)
    const goldToNextLevel = xpPurchasesToLevel * BUY_XP_COST
    if (hud.gold < BUY_XP_COST) return abstain("insufficient_gold_for_one_purchase")
    if (settings.levelUpReserveGold !== undefined &&
        hud.gold < goldToNextLevel + settings.levelUpReserveGold) return abstain("insufficient_level_budget")

    const id = `hud-${at.frame}`
    const evidence = new Map([[id, { kind: "frame", at }], ["configured-catalog", { kind: "reference" }]])
    const observed = value => ({ status: "observed", value, evidence_ids: [id] })
    const catalog = value => ({ status: "observed", value, evidence_ids: ["configured-catalog"] })
    const shop = hud.shopSlots.map(slot => !slot ? null : slot.kind === "empty" ? observed({ kind: "empty" })
      : observed({ kind: "champion", identity: observed({ id: slot.id }),
        cost_tier: observed(slot.cost), price: observed(slot.price) }))
    const input = { data_kind: "vod", match: { set: catalog("19"), patch: catalog(config.patch) } }
    const snapshot = { id, at, stage: observed(hud.stage), phase: observed("planning"), view: observed("self"),
      self: { gold: observed(hud.gold), level: observed(hud.level), hp: observed(hud.hp), xp: observed(xp),
        reroll_price: observed(hud.rerollPrice), shop } }
    const result = decideSnapshot(input, config, { ...settings, evidence }, snapshot,
      { target: null, assumeBenchSpace: false })
    const lagMs = Math.max(0, now() - hud.scheduledAtMs)
    if (lagMs >= maxAgeMs) return { ...abstain("state_expired_before_emit"), lagMs }
    if (result.action !== "xp") return { ...abstain(result.reason ?? "no_supported_action"), lagMs }
    return { ...context, ...result, assumptions: { phase: "planning", view: "self", patchSource: "configured_catalog" },
      lagMs, validUntilMediaMs: hud.mediaTimeMs + maxAgeMs }
  }
}

// This adapter accepts a clip selected by the caller as self-view planning.
// It has no access to VOD labels or later snapshots.
export function createHudRollDecider(config, {
  assumeBenchSpace = false, useObservedRollBench = false, shopActionOnly = false,
  now = Date.now, maxAgeMs = 250,
} = {}) {
  const settings = prepareConfig(config)
  const targets = Object.values(config.rollContext ?? {})
  const purchaseOnly = config.purchaseMode === "visible_bench"
  const validMode = purchaseOnly ? targets.length === 0 && Object.keys(settings.priorities).length === 1
    : config.purchaseMode === undefined && targets.length === 1
  if (config.dataKind !== "vod" || !validMode || !positive(maxAgeMs)) {
    throw Error("HUD pilot requires a VOD configuration with one roll target or one visible-bench purchase priority")
  }
  return hud => {
    const at = { frame: hud.frame, pts: hud.pts }
    const id = `hud-${at.frame}`
    const context = { at, mediaTimeMs: hud.mediaTimeMs, snapshotId: id }
    const abstain = reason => ({ ...context, type: "abstain", reason, validUntilMediaMs: null })
    if (hud.set !== 19 || hud.patch !== config.patch) return abstain("patch_unconfirmed")
    if (!hud.hudDetected || !integer(at.frame) || !Number.isSafeInteger(at.pts) ||
        !Number.isFinite(hud.mediaTimeMs) || !Number.isFinite(hud.scheduledAtMs) ||
        !integer(hud.round, 1) || hud.round > 7 || !Array.isArray(hud.shopSlots)) return abstain("hud_unobserved")
    const catalogId = "configured-catalog"
    const evidence = new Map([[id, { kind: "frame", at }], [catalogId, { kind: "reference" }]])
    const observed = value => ({ status: "observed", value, evidence_ids: [id] })
    const catalogReading = value => ({ ...observed(value), evidence_ids: [catalogId] })
    const shop = hud.shopSlots.map(slot => {
      if (!slot) return null
      if (slot.kind === "empty") return observed({ kind: "empty" })
      return observed({ kind: "champion", identity: observed({ id: slot.id }),
        cost_tier: observed(slot.cost), price: observed(slot.price) })
    })
    const input = { data_kind: "vod", match: { set: catalogReading(String(hud.set)), patch: catalogReading(hud.patch) } }
    const benchSlot = integer(hud.benchFreeSlot, 1) && hud.benchFreeSlot <= 9
      ? hud.benchFreeSlot : null
    const purchaseBenchSlot = purchaseOnly ? benchSlot : null
    const rollBenchSlot = !purchaseOnly && useObservedRollBench ? benchSlot : null
    if (benchSlot === null && (purchaseOnly || (useObservedRollBench && !assumeBenchSpace))) {
      return abstain("bench_vacancy_unobserved")
    }
    const snapshot = { id, at, stage: observed(hud.stage), self: {
      gold: observed(hud.gold), hp: observed(hud.hp), level: observed(hud.level),
      xp: observed(hud.xp), reroll_price: observed(hud.rerollPrice), shop,
    } }
    const result = decideSnapshot(input, config, { ...settings, evidence }, snapshot,
      { target: targets[0], assumeBenchSpace, purchaseBenchSlot, rollBenchSlot, shopActionOnly })
    const lagMs = Math.max(0, now() - hud.scheduledAtMs)
    if (lagMs >= maxAgeMs) return { ...abstain("state_expired_before_emit"), lagMs }
    if (result.action !== (purchaseOnly ? "buy" : "roll")) return { ...abstain(result.reason ?? "no_supported_action"), lagMs }
    return { ...context, ...result, lagMs, validUntilMediaMs: hud.mediaTimeMs + maxAgeMs }
  }
}

export function createHudCombinedDecider({ actionOrder, buy, roll, xp, planningWindows }, options = {}) {
  const actions = ["buy", "roll", "xp"]
  if (!Array.isArray(actionOrder) || actionOrder.length !== actions.length ||
      !actions.every(action => actionOrder.includes(action))) {
    throw Error("combined replay action order must contain buy, roll and xp once each")
  }
  if (buy?.purchaseMode !== "visible_bench" || !roll || roll.purchaseMode !== undefined ||
      !xp || buy.patch !== roll.patch || buy.patch !== xp.patch) {
    throw Error("combined replay requires buy, roll and XP configurations for the same patch")
  }
  if (options.assumeBenchSpace) throw Error("combined replay requires observed bench availability")
  if (planningWindows !== undefined && (!Array.isArray(planningWindows) || !planningWindows.length ||
      planningWindows.some((window, index) => !Number.isSafeInteger(window?.startPts) ||
        !Number.isSafeInteger(window.endPts) || window.startPts >= window.endPts ||
        (index > 0 && window.startPts < planningWindows[index - 1].endPts)))) {
    throw Error("planning windows must contain ordered, non-overlapping source PTS intervals")
  }
  const now = options.now ?? Date.now
  const deciders = {
    buy: createHudRollDecider(buy, { ...options, shopActionOnly: true }),
    roll: createHudRollDecider(roll, { ...options, shopActionOnly: true, useObservedRollBench: true }),
    xp: createHudXpDecider(xp, options),
  }
  return hud => {
    let validUntilMediaMs = Infinity
    if (planningWindows) {
      const window = planningWindows.find(({ startPts, endPts }) => startPts <= hud.pts && hud.pts < endPts)
      const abstain = reason => ({ type: "abstain", reason, at: { frame: hud.frame, pts: hud.pts },
        snapshotId: `hud-${hud.frame}`, mediaTimeMs: hud.mediaTimeMs, validUntilMediaMs: null })
      const [numerator, denominator] = hud.timeBase ?? []
      if (!window || !integer(numerator, 1) || !integer(denominator, 1) ||
          !Number.isFinite(hud.scheduledAtMs) || !Number.isFinite(hud.mediaTimeMs)) {
        return abstain("planning_window_unconfirmed")
      }
      const remainingMs = (window.endPts - hud.pts) * numerator * 1000 / denominator
      if (now() + 1 >= hud.scheduledAtMs + remainingMs) return abstain("planning_window_ended")
      validUntilMediaMs = hud.mediaTimeMs + remainingMs
    }
    const actionReasons = {}
    let abstain
    for (const action of actionOrder) {
      const result = deciders[action](hud)
      if (result.type === "suggestion") {
        return { ...result, validUntilMediaMs: Math.min(validUntilMediaMs, result.validUntilMediaMs) }
      }
      abstain ??= result
      actionReasons[action] = result.reason
    }
    return { ...abstain, reason: "no_combined_action", actionReasons }
  }
}

export async function replayRealtime(input, config, emit, {
  speed = 1, maxAgeMs = 250, now = () => performance.now(), sleep = ms => delay(ms),
} = {}) {
  if (!(speed === 0 || positive(speed)) || !positive(maxAgeMs)) throw Error("invalid playback timing")
  const prepared = prepare(input, config)
  const started = now()
  let expiry = null
  async function waitAt(mediaTimeMs) {
    if (speed === 0) return
    const remaining = started + mediaTimeMs / speed - now()
    if (remaining > 0) await sleep(remaining)
  }
  async function invalidateExpired() {
    await waitAt(expiry)
    emit({ type: "invalidate", mediaTimeMs: expiry, reason: "state_expired" })
    expiry = null
  }
  for (const { at, event, snapshot } of prepared.timeline) {
    const mediaTimeMs = prepared.time(at.pts)
    if (expiry !== null && expiry <= mediaTimeMs) await invalidateExpired()
    await waitAt(mediaTimeMs)
    if (event) {
      emit({ type: "invalidate", at, mediaTimeMs, reason: event.type, eventId: event.id })
      expiry = null
      continue
    }
    let result = decideSnapshot(input, config, prepared, snapshot)
    const lagMs = speed === 0 ? 0 : Math.max(0, (now() - started) * speed - mediaTimeMs)
    if (lagMs >= maxAgeMs) result = { type: "abstain", reason: "state_expired_before_emit" }
    expiry = result.type === "suggestion" ? mediaTimeMs + maxAgeMs : null
    emit({ ...result, at, mediaTimeMs, snapshotId: snapshot.id, lagMs, validUntilMediaMs: expiry })
  }
  if (expiry !== null) await invalidateExpired()
}
