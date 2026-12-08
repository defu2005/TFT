import { decide, actionName } from "./decide.js"

export const VALID_VISIBILITIES = Object.freeze(["visible", "occluded", "blurred", "out_of_view", "unknown"])
export const DEFAULT_MAX_STALENESS_MS = 30000

const FIELD_NAMES = ["gold", "level", "hp", "stage", "shop", "board", "bench"]
const SENSITIVE_FIELDS = ["gold", "level", "hp", "shop"]

/** Return a clean belief snapshot with every tracked observation unknown. */
export function createBeliefState() {
  const fields = Object.fromEntries(FIELD_NAMES.map(name => [name, emptyField()]))
  fields.shop.slots = Array.from({ length: 5 }, emptyField)
  return { fields, unknownPolicy: "unknown != 0", updatedAtMs: null }
}

/**
 * Return a new belief snapshot after incorporating an observation.
 * Missing and unreadable data stay null; historical values are retained separately.
 */
export function updateBeliefState(prev, observation = {}, nowMs = Date.now()) {
  const obs = observation && typeof observation === "object" ? observation : {}
  const previous = prev?.fields ? prev : createBeliefState()
  const fields = {}
  const topVisibility = obs.visibility
  const aliases = { gold: "hudGoldUnknown", level: "hudLevelUnknown", hp: "hpUnknown", stage: "stageUnknown" }

  for (const name of FIELD_NAMES) {
    const prior = previous.fields[name] ?? emptyField()
    const hasValue = Object.hasOwn(obs, name)
    const rawEntry = hasValue ? obs[name] : undefined
    const isMetaObj = Boolean(
      rawEntry
      && typeof rawEntry === "object"
      && !Array.isArray(rawEntry)
      && (Object.hasOwn(rawEntry, "visibility") || Object.hasOwn(rawEntry, "value"))
    )
    const metadata = isMetaObj ? rawEntry : null
    let rawValue = metadata ? (Object.hasOwn(metadata, "value") ? metadata.value : undefined) : rawEntry
    let visibility = metadata?.visibility ?? obs.fieldVisibility?.[name] ?? topVisibility
    const confidence = metadata?.confidence ?? obs.confidences?.[name]
    const forcedUnknown = Boolean(aliases[name] && obs[aliases[name]] === true)

    const shopSlotVisProvided = name === "shop" && Array.isArray(obs.shopSlotVisibility)
    if (!hasValue && visibility == null && confidence == null && !forcedUnknown && !shopSlotVisProvided) {
      fields[name] = refreshStaleness(prior, nowMs, name === "shop")
      continue
    }

    if (forcedUnknown) {
      visibility = "unknown"
    } else if (visibility == null) {
      visibility = rawValue != null ? "visible" : "unknown"
    }
    if (!VALID_VISIBILITIES.includes(visibility)) visibility = "unknown"

    if (name === "shop") {
      fields.shop = updateShop(prior, rawValue, metadata ? Object.hasOwn(metadata, "value") : hasValue, visibility, confidence, obs.shopSlotVisibility, nowMs)
    } else if (visibility === "visible" && rawValue != null) {
      fields[name] = visibleField(rawValue, confidence, nowMs)
    } else {
      const safeVis = visibility === "visible" ? "unknown" : visibility
      fields[name] = missingField(prior, safeVis, nowMs)
    }
  }

  return { ...previous, fields, unknownPolicy: "unknown != 0", updatedAtMs: nowMs }
}

/** Convert observed belief values to the input shape accepted by decide(). */
export function buildDecideStateFromBelief(beliefState, context = {}) {
  const fields = beliefState?.fields ?? createBeliefState().fields
  const maxStalenessMs = context.maxStalenessMs === undefined ? DEFAULT_MAX_STALENESS_MS : context.maxStalenessMs
  const gold = currentValue(fields.gold, maxStalenessMs)
  const level = currentValue(fields.level, maxStalenessMs)
  const hp = currentValue(fields.hp, maxStalenessMs)
  const stage = currentValue(fields.stage, maxStalenessMs)
  const shopField = fields.shop ?? emptyField()
  const slots = Array.isArray(shopField.slots) ? shopField.slots : []
  const shop = Array.from({ length: 5 }, (_, i) => {
    const slot = slots[i]
    if (slot) return currentValue(slot, maxStalenessMs)
    return isStaleOrUnreadable(shopField, maxStalenessMs) ? null : (shopField.value?.[i] ?? null)
  })
  const shopUnknownSlots = []
  for (let i = 0; i < 5; i++) {
    const slot = slots[i]
    if (slot ? isStaleOrUnreadable(slot, maxStalenessMs) : isStaleOrUnreadable(shopField, maxStalenessMs)) {
      shopUnknownSlots.push(i)
    }
  }

  const state = {
    gold,
    level,
    hp,
    stage,
    shop,
    board: currentValue(fields.board, maxStalenessMs),
    bench: currentValue(fields.bench, maxStalenessMs),
    hudGoldUnknown: gold == null,
    hudLevelUnknown: level == null,
    shopUnknownSlots,
  }
  for (const key of ["target", "freeRolls", "rules", "useStaleFallbackForBounds"]) {
    if (Object.hasOwn(context, key)) state[key] = context[key]
  }
  return state
}

/** Compare the observed recommendation with plausible values for unreadable fields. */
export function assessDecisionSensitivity(beliefState, decisionCtx = {}, decideFn = decide, rules, profile) {
  const maxStalenessMs = decisionCtx.maxStalenessMs === undefined ? DEFAULT_MAX_STALENESS_MS : decisionCtx.maxStalenessMs
  const baseState = buildDecideStateFromBelief(beliefState, decisionCtx)
  const effectiveRules = rules ?? decisionCtx.rules
  const baseDecision = runDecision(decideFn, baseState, effectiveRules, profile)
  const fields = beliefState?.fields ?? {}
  const scenariosByField = new Map()
  const allScenarios = []

  for (const name of SENSITIVE_FIELDS) {
    const field = fields[name]
    const items = []
    if (name === "shop") {
      const unknownSlots = baseState.shopUnknownSlots
      if (!unknownSlots.length) continue
      items.push(runDecision(decideFn, withShopHypothesis(baseState, unknownSlots, null), effectiveRules, profile))
      if (decisionCtx.target) {
        const unit = { ...decisionCtx.target, price: decisionCtx.target.price ?? decisionCtx.target.cost }
        items.push(runDecision(decideFn, withShopHypothesis(baseState, unknownSlots, unit), effectiveRules, profile))
      }
      scenariosByField.set("shop", items)
      allScenarios.push(...items)
      continue
    }

    if (!isUnavailable(field, maxStalenessMs)) continue
    const prior = field?.lastKnownValue
    const hypotheses = fieldHypotheses(name, prior)
    for (const value of hypotheses) {
      const state = { ...baseState, [name]: value }
      if (name === "gold") state.hudGoldUnknown = false
      if (name === "level") state.hudLevelUnknown = false
      items.push(runDecision(decideFn, state, effectiveRules, profile))
    }
    scenariosByField.set(name, items)
    allScenarios.push(...items)
  }

  const blockingMissingFields = []
  const nonBlockingMissingFields = []
  for (const name of SENSITIVE_FIELDS) {
    const field = fields[name]
    const missing = name === "shop" ? baseState.shopUnknownSlots.length > 0 : isUnavailable(field, maxStalenessMs)
    if (!missing) continue
    const alternatives = scenariosByField.get(name) ?? []
    const changed = alternatives.some(decision => !sameDecision(baseDecision, decision))
    ;(changed ? blockingMissingFields : nonBlockingMissingFields).push(name)
  }

  const changedCount = allScenarios.filter(item => !sameDecision(baseDecision, item)).length
  const actionSensitive = blockingMissingFields.length > 0
  const confidence = allScenarios.length ? clamp(1 - changedCount / allScenarios.length) : 1
  return {
    baseDecision,
    scenariosEvaluated: allScenarios.length + 1,
    blockingMissingFields,
    nonBlockingMissingFields,
    actionSensitive,
    confidence,
    promptUserHint: actionSensitive
      ? `Confirm ${blockingMissingFields.join(" and ")} before acting; the recommendation may change.`
      : null,
  }
}

function emptyField() {
  return { value: null, lastKnownValue: null, confidence: 0, visibility: "unknown", observedAtMs: null, stalenessMs: null }
}

function visibleField(value, confidence, nowMs) {
  return {
    value,
    lastKnownValue: value,
    confidence: confidence == null ? 1 : clamp(Number(confidence)),
    visibility: "visible",
    observedAtMs: nowMs,
    stalenessMs: 0,
  }
}

function missingField(prior, visibility, nowMs) {
  const safeVis = visibility === "visible" ? "unknown" : visibility
  return {
    ...prior,
    value: null,
    confidence: safeVis === "unknown" ? 0 : clamp((prior.confidence ?? 0) * 0.5),
    visibility: safeVis,
    stalenessMs: prior.observedAtMs == null ? null : Math.max(0, nowMs - prior.observedAtMs),
  }
}

function refreshStaleness(prior, nowMs, isShop) {
  const stalenessMs = prior.observedAtMs == null ? null : Math.max(0, nowMs - prior.observedAtMs)
  if (!isShop) return { ...prior, stalenessMs }
  const slots = Array.isArray(prior.slots)
    ? prior.slots.map(slot => ({
      ...slot,
      stalenessMs: slot.observedAtMs == null ? null : Math.max(0, nowMs - slot.observedAtMs),
    }))
    : Array.from({ length: 5 }, emptyField)
  return { ...prior, stalenessMs, slots }
}

function updateShop(prior, rawValue, hasValue, outerVisibility, confidence, slotVisibilities = [], nowMs) {
  const oldSlots = Array.isArray(prior.slots) ? prior.slots : Array.from({ length: 5 }, emptyField)
  const input = Array.isArray(rawValue) ? rawValue : []
  const slots = Array.from({ length: 5 }, (_, index) => {
    const supplied = hasValue && Array.isArray(rawValue) && index < input.length
    const entry = supplied ? input[index] : undefined
    const entryMeta = entry && typeof entry === "object" && Object.hasOwn(entry, "visibility") ? entry : null
    const rawSlotVis = entryMeta?.visibility ?? slotVisibilities?.[index] ?? (supplied ? outerVisibility : "unknown")
    const slotVisibility = VALID_VISIBILITIES.includes(rawSlotVis) ? rawSlotVis : "unknown"
    const entryValue = entryMeta && Object.hasOwn(entryMeta, "value") ? entryMeta.value : entry

    if (slotVisibility === "visible" && supplied) {
      return entryValue == null
        ? { ...visibleField(null, entryMeta?.confidence ?? confidence, nowMs), lastKnownValue: oldSlots[index]?.lastKnownValue ?? null }
        : visibleField(entryValue, entryMeta?.confidence ?? confidence, nowMs)
    }
    const safeSlotVis = slotVisibility === "visible" ? "unknown" : slotVisibility
    return missingField(oldSlots[index] ?? emptyField(), safeSlotVis, nowMs)
  })

  const anyVisible = slots.some(slot => slot.visibility === "visible")
  const visibleValues = anyVisible ? slots.map(slot => (slot.visibility === "visible" ? slot.value : null)) : null
  const lastKnownValue = anyVisible
    ? visibleValues.slice()
    : (Array.isArray(prior.value) ? prior.value.slice() : prior.lastKnownValue ?? null)
  const safeOuterVis = outerVisibility === "visible" ? "unknown" : outerVisibility

  return {
    value: visibleValues,
    lastKnownValue,
    confidence: confidence == null ? (anyVisible ? 1 : 0) : clamp(Number(confidence)),
    visibility: anyVisible ? "visible" : safeOuterVis,
    observedAtMs: anyVisible ? nowMs : prior.observedAtMs,
    stalenessMs: anyVisible ? 0 : prior.observedAtMs == null ? null : Math.max(0, nowMs - prior.observedAtMs),
    slots,
  }
}

function fieldHypotheses(name, prior) {
  const numericPrior = typeof prior === "number" && Number.isFinite(prior) ? prior : null
  if (name === "gold") {
    return [...new Set([0, numericPrior ?? 20, (numericPrior ?? 20) + 10])]
  }
  if (name === "hp") {
    return [80, 14]
  }
  if (name === "level") {
    return [...new Set([numericPrior ?? 4, Math.min(10, (numericPrior ?? 7) + 1), 8])]
  }
  return [numericPrior ?? 2]
}

function isExpired(field, maxStalenessMs) {
  return Number.isFinite(maxStalenessMs) && typeof field?.stalenessMs === "number" && field.stalenessMs > maxStalenessMs
}

function isStaleOrUnreadable(field, maxStalenessMs) {
  return !field || field.visibility !== "visible" || isExpired(field, maxStalenessMs)
}

function currentValue(field, maxStalenessMs = DEFAULT_MAX_STALENESS_MS) {
  if (isStaleOrUnreadable(field, maxStalenessMs)) return null
  return field.value
}

function isUnavailable(field, maxStalenessMs = DEFAULT_MAX_STALENESS_MS) {
  return isStaleOrUnreadable(field, maxStalenessMs) || field.value == null
}

function runDecision(decideFn, state, rules, profile) {
  const out = {}
  decideFn(state, out, null, rules, profile)
  return { action: out.action, actionName: actionName(out.action), slot: out.slot ?? -1, bench: out.bench ?? -1, score: out.score ?? 0 }
}

function sameDecision(a, b) {
  return a.action === b.action && a.slot === b.slot && a.bench === b.bench
}

function withShopHypothesis(base, unknownSlots, unit) {
  const shop = base.shop.slice()
  for (const slot of unknownSlots) shop[slot] = null
  if (unit != null && unknownSlots.length > 0) shop[unknownSlots[0]] = unit
  return { ...base, shop, shopUnknownSlots: [] }
}

function clamp(value) {
  if (!Number.isFinite(value)) return 0
  return Math.max(0, Math.min(1, value))
}
