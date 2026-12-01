import { buildProfile } from "../data/profileFile.js"
import { BUY_XP_COST, LEVEL_BY_STAGE, MAX_INTEREST, REROLL_COST } from "../data/profile.js"
import { actionName, decide, NO_RULES } from "../engine/decide.js"
import { explain } from "../engine/reason.js"
import { assessEconomyFields, validateObservationFields } from "./observations.js"

const clocks = new Set(["match", "utc", "media"])
const labels = new Set(["real", "synthetic"])
const token = value => typeof value === "string" && /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(value)
const integer = (value, min = 0, max = 2147483647) => Number.isSafeInteger(value) && value >= min && value <= max

function requireReplay(condition, reason) {
  if (!condition) throw new Error("offline decision replay: " + reason)
}

function prepareKnowledge(bundle) {
  if (bundle == null) return null
  requireReplay(bundle.schema === "tft.economy-knowledge.v1" && labels.has(bundle.label) &&
    token(bundle.set) && token(bundle.patch) && ["candidate", "verified", "synthetic"].includes(bundle.status) &&
    Array.isArray(bundle.references) && bundle.references.length && bundle.references.every(token),
  "invalid knowledge identity or evidence references")
  if (bundle.status === "candidate") return {bundle}
  requireReplay((bundle.status === "verified" && bundle.label === "real") ||
    (bundle.status === "synthetic" && bundle.label === "synthetic"), "knowledge status does not match its label")
  requireReplay(bundle.mechanics?.buyXpCost === BUY_XP_COST && bundle.mechanics?.rerollCost === REROLL_COST &&
    bundle.mechanics?.interestStep === 10 && bundle.mechanics?.maxInterest === MAX_INTEREST,
  "knowledge mechanics differ from the engine")
  const {maxCost, shopOdds, poolCopies, champsPerCost} = bundle.profile ?? {}
  requireReplay(integer(maxCost, 1, 9) && Array.isArray(shopOdds) && shopOdds.length >= 2 &&
    Array.isArray(poolCopies) && Array.isArray(champsPerCost) && shopOdds[0] === null &&
    shopOdds.slice(1).every(row => Array.isArray(row) && row.every(Number.isFinite)) &&
    poolCopies.every(value => integer(value)) && champsPerCost.every(value => integer(value)),
  "knowledge must provide complete odds, pool and tier tables")
  const profile = buildProfile({set: bundle.set, base: {maxCost, shopOdds, poolCopies, champsPerCost}}, bundle.patch)
  requireReplay(Array.isArray(bundle.roster) && bundle.roster.length, "knowledge requires a roster")
  const roster = new Map()
  for (const entry of bundle.roster) {
    requireReplay(token(entry?.id) && integer(entry.cost, 1, profile.maxCost) && !roster.has(entry.id), "invalid roster entry")
    roster.set(entry.id, entry.cost)
  }
  return {bundle, profile, roster}
}

function prepareContext(context) {
  if (context == null) return null
  requireReplay(context.schema === "tft.offline-decision-context.v1" && token(context.matchId) &&
    labels.has(context.label) && clocks.has(context.timeBasis) && token(context.set) && token(context.patch) &&
    token(context.patchEvidenceId) && Array.isArray(context.frames) && context.frames.length,
  "invalid context identity or patch evidence")
  const frames = new Map()
  for (const item of context.frames) {
    requireReplay(integer(item?.timeMs, 0, Number.MAX_SAFE_INTEGER) && token(item.evidenceId) &&
      !frames.has(item.timeMs), "invalid or duplicated context timestamp")
    frames.set(item.timeMs, item)
  }
  return {identity: context, frames}
}

function isContextForMatch(context, snapshot) {
  return ["matchId", "label", "timeBasis", "set", "patch"].every(key => context[key] === snapshot[key])
}

function fieldsAtSnapshot(snapshot) {
  requireReplay(snapshot.fields && typeof snapshot.fields === "object" && !Array.isArray(snapshot.fields),
    "invalid snapshot fields")
  const fields = {}
  for (const [name, slot] of Object.entries(snapshot.fields)) {
    requireReplay(slot && Array.isArray(slot.evidence) && (slot.status !== "observed" || slot.evidence.length &&
      slot.evidence.every(entry => entry?.status === "observed" && token(entry.evidenceId) &&
        token(entry.streamId) && integer(entry.timeMs, 0, snapshot.timeMs) &&
        snapshot.timeMs - entry.timeMs <= snapshot.maxAgeMs)), "missing or stale observed evidence for " + name)
    fields[name] = {status: slot.status, value: slot.value}
  }
  validateObservationFields(fields)
  return fields
}

function stateForEngine(fields, context, knowledge) {
  const {board, bench, freeRolls, target, shop: shopContext} = context
  const {roster, profile} = knowledge
  const unit = value => value && roster.has(value.id) && integer(value.star, 1, 3)
  if (!Array.isArray(board) || !board.every(unit)) return {reason: "context_board"}
  if (!Array.isArray(bench) || bench.length !== 9 ||
      !bench.every(value => value === null || (unit(value) && integer(value.priority) && integer(value.sellValue)))) {
    return {reason: "context_bench"}
  }
  if (!integer(freeRolls)) return {reason: "context_free_rolls"}
  if (target !== null && (!target || roster.get(target.id) !== target.cost ||
      !integer(target.cost, 1, profile.maxCost) || !integer(target.priority, 1) ||
      !integer(target.copiesLeft, 1, profile.poolCopies[target.cost]))) return {reason: "context_target"}
  if (!Array.isArray(shopContext) || shopContext.length !== 5) return {reason: "context_shop"}
  const shop = []
  for (const [index, slot] of fields.shop.value.entries()) {
    const details = shopContext[index]
    if (slot.kind === "empty") {
      if (details !== null) return {reason: "context_shop"}
      shop.push(null)
      continue
    }
    if (roster.get(slot.id) !== slot.cost || !profile.champsPerCost[slot.cost] || !profile.poolCopies[slot.cost]) {
      return {reason: "roster_shop_mismatch"}
    }
    if (!details || details.id !== slot.id || !integer(details.priority) ||
        !integer(details.takenByOthers, 0, profile.poolCopies[slot.cost])) return {reason: "context_shop"}
    shop.push({id: slot.id, cost: slot.cost, price: slot.price, priority: details.priority,
      takenByOthers: details.takenByOthers})
  }
  return {state: {board, bench, freeRolls, target, shop, gold: fields.gold.value, hp: fields.hp.value,
    level: fields.level.value, stage: fields.stage.value, round: fields.round.value,
    xp: fields.xp.value.current, xpToNext: fields.xp.value.needed, phase: fields.phase.value}}
}

export function replayOfflineDecisions(snapshots, {
  knowledge: inputKnowledge, context: inputContext, includeAbstentions = false,
} = {}) {
  const knowledge = prepareKnowledge(inputKnowledge)
  const context = prepareContext(inputContext)
  const reasons = Object.create(null)
  const decisions = []
  const abstentions = []
  let previous = null
  let count = 0
  for (const snapshot of snapshots) {
    requireReplay(snapshot?.schema === "tft.observation.timeline.v1" && token(snapshot.matchId) &&
      labels.has(snapshot.label) && clocks.has(snapshot.timeBasis) &&
      integer(snapshot.timeMs, 0, Number.MAX_SAFE_INTEGER) && integer(snapshot.maxAgeMs, 0, Number.MAX_SAFE_INTEGER) &&
      (snapshot.set === null || token(snapshot.set)) && (snapshot.patch === null || token(snapshot.patch)) &&
      (!previous || (["matchId", "label", "timeBasis", "maxAgeMs"].every(key => snapshot[key] === previous[key]) &&
        ["set", "patch"].every(key => previous[key] === null || snapshot[key] === previous[key]) &&
        snapshot.timeMs > previous.timeMs)), "timeline must contain one ordered match")
    previous = snapshot
    count++
    const fields = fieldsAtSnapshot(snapshot)
    const knowledgeMatches = knowledge &&
      ["set", "patch", "label"].every(key => knowledge.bundle[key] === snapshot[key])
    const rosterTiers = []
    if (knowledgeMatches && knowledge.roster && fields.shop.status === "observed") {
      fields.shop.value = fields.shop.value.map((slot, index) => {
        if (slot.kind !== "champion" || slot.cost !== null) return slot
        const cost = knowledge.roster.get(slot.id)
        if (cost === undefined) return slot
        rosterTiers.push({slot: index, id: slot.id, cost})
        return {...slot, cost}
      })
    }
    const missing = [...assessEconomyFields(fields, snapshot.set, snapshot.patch).missing]
    if (fields.shop.value?.some(slot => slot.kind === "offer")) missing.push("special_offer")
    for (const field of ["phase", "round", "xp"]) {
      if (fields[field]?.status !== "observed") missing.push(field)
    }
    if (fields.phase?.status === "observed" && fields.phase.value !== "planning") missing.push("not_planning")
    if (!knowledge) missing.push("knowledge_missing")
    else if (!knowledge.profile) missing.push("knowledge_candidate")
    else if (!knowledgeMatches) missing.push("knowledge_mismatch")
    const companion = context?.frames.get(snapshot.timeMs)
    if (!companion || !isContextForMatch(context.identity, snapshot)) missing.push("exact_context_missing")

    let state
    if (!missing.length) {
      if (!knowledge.profile.shopOdds[fields.level.value] || !LEVEL_BY_STAGE[fields.stage.value]) {
        missing.push("state_outside_rule_tables")
      } else {
        const prepared = stateForEngine(fields, companion, knowledge)
        if (prepared.reason) missing.push(prepared.reason)
        else state = prepared.state
      }
    }
    if (missing.length) {
      for (const reason of missing) reasons[reason] = (reasons[reason] ?? 0) + 1
      if (includeAbstentions) abstentions.push({timeMs: snapshot.timeMs, reasons: missing})
      continue
    }

    const trace = []
    const result = decide(state, {}, trace, NO_RULES, knowledge.profile)
    const explanation = explain(state, result, trace, "Xác suất xấp xỉ theo hồ sơ đã ghim và giả định các ô độc lập.")
    decisions.push({timeMs: snapshot.timeMs, action: actionName(result.action), slot: result.slot, bench: result.bench,
      score: result.score, explanation, contextEvidenceId: companion.evidenceId,
      ...(rosterTiers.length ? {rosterTiers} : {}),
      fieldEvidenceIds: Object.fromEntries(Object.entries(snapshot.fields).map(([key, entry]) =>
        [key, entry.evidence.map(item => item.evidenceId)]))})
  }
  requireReplay(previous, "empty timeline")
  return {schema: "tft.offline-decision-report.v1", matchId: previous.matchId, label: previous.label,
    set: previous.set, patch: previous.patch, timeBasis: previous.timeBasis, maxAgeMs: previous.maxAgeMs,
    snapshots: count, evaluated: decisions.length, abstained: count - decisions.length, reasons,
    patchEvidenceId: context?.identity.patchEvidenceId ?? null, knowledgeReferences: knowledge?.bundle.references ?? [],
    accuracy: null, decisions, ...(includeAbstentions ? {abstentions} : {})}
}
