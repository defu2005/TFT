import { createAdvisorySession, stepAdvisorySession } from "./advisoryOrchestrator.js"

const SCHEMA = "tft.coach.ar_vision_normalized.v1"
const BRIDGE_SCHEMA = "tft.coach.ar_bridge.v1"
const UNKNOWN_POLICY = "unknown != 0"
const VALID_EVIDENCE_KINDS = ["real", "synthetic", "unknown"]

/** Convert only finite numeric JSON values; unreadable values remain unknown. */
export function numOrNull(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : null
}

/** Normalize a local vision frame into the advisory engine observation contract. */
export function normalizeArVisionFrame(frame, { nowMs } = {}) {
  if (!frame || typeof frame !== "object" || Array.isArray(frame)) {
    throw new TypeError("frame must be an object")
  }

  rejectHoldoutMetadata(frame)
  const rawKind = frame.evidence_kind ?? frame.evidenceKind ?? "unknown"
  if (typeof rawKind !== "string" || !VALID_EVIDENCE_KINDS.includes(rawKind)) {
    throw new TypeError(`evidence_kind must be one of: ${VALID_EVIDENCE_KINDS.join(", ")}`)
  }

  const occluded = frame.occluded === true
    || frame.hudDetected === false
    || frame.tracker_state === "occluded"
    || frame.tracker_state === "lost"
  const observedAtMs = Number.isFinite(nowMs)
    ? nowMs
    : numOrNull(frame.observed_at_ms ?? frame.observedAtMs ?? frame.timestamp_ms ?? frame.timestampMs) ?? Date.now()
  const numeric = (key, aliases = []) => occluded ? null : numOrNull(firstDefined(frame, [key, ...aliases]))
  const gold = numeric("gold", ["gold_current", "goldCurrent"])
  const level = numeric("level", ["level_current", "levelCurrent"])
  const hp = numeric("hp", ["hp_current", "hpCurrent"])
  const stage = numeric("stage", ["stage_current", "stageCurrent"])
  const icons = Array.isArray(frame.shopIcons) ? frame.shopIcons : []
  const prices = Array.isArray(frame.shopPrices) ? frame.shopPrices : []
  const shop = Array.from({ length: Math.max(icons.length, prices.length) }, (_, index) => {
    const champion = icons[index]
    const championId = typeof champion === "string" && champion.length > 0
      ? champion
      : champion && typeof champion === "object"
        ? (typeof champion.id === "string" && champion.id ? champion.id
          : typeof champion.championId === "string" && champion.championId ? champion.championId : null)
        : null
    const price = numOrNull(prices[index])
    const unknown = occluded || championId == null || price == null
    return {
      id: unknown ? null : championId,
      cost: unknown ? null : price,
      price: unknown ? null : price,
      unknown,
      ...(champion && typeof champion === "object" && champion.name != null ? { name: champion.name } : {}),
    }
  })
  const xpCurrent = numeric("xp_current", ["xpCurrent"])
  const xpTarget = numeric("xp_target", ["xpTarget"])
  const observation = {
    gold,
    level,
    hp,
    stage,
    shop: occluded ? null : shop,
    visibility: occluded ? "occluded" : "visible",
    ...(!occluded ? {
      hudGoldUnknown: gold === null,
      hudLevelUnknown: level === null,
      hpUnknown: hp === null,
      stageUnknown: stage === null,
    } : {}),
  }

  return {
    schema: SCHEMA,
    unknownPolicy: UNKNOWN_POLICY,
    evidenceKind: rawKind,
    observedAtMs,
    occluded,
    trackerState: frame.tracker_state ?? (occluded ? "occluded" : "locked"),
    hudDetected: !occluded && frame.hudDetected === true,
    gold,
    level,
    hp,
    stage,
    xp: {
      text: frame.xp_text ?? frame.xpText ?? null,
      current: xpCurrent,
      target: xpTarget,
      unknown: frame.xpUnknown !== false && xpCurrent === null,
    },
    shop,
    observation,
  }
}

/** Bridge normalized vision observations into the immutable advisory session API. */
export function createArAdvisoryBridge(options = {}) {
  let session = createAdvisorySession(options)
  let activeEvidenceKind = options.evidence_kind ?? "unknown"

  return Object.freeze({
    ingestVisionFrame(frame, { nowMs } = {}) {
      const normalized = normalizeArVisionFrame(frame, { nowMs })
      if ((activeEvidenceKind === "real" && normalized.evidenceKind === "synthetic")
        || (activeEvidenceKind === "synthetic" && normalized.evidenceKind === "real")) {
        throw new TypeError(`${activeEvidenceKind} advisory session cannot ingest ${normalized.evidenceKind} context`)
      }
      if (activeEvidenceKind === "unknown" && normalized.evidenceKind !== "unknown") {
        activeEvidenceKind = normalized.evidenceKind
        const typedSession = createAdvisorySession({ ...options, evidence_kind: activeEvidenceKind })
        session = Object.freeze({ ...typedSession, belief: session.belief, stepCount: session.stepCount })
      }

      const result = stepAdvisorySession(session, normalized.observation, {
        evidence_kind: normalized.evidenceKind,
      }, normalized.observedAtMs)
      session = result.session
      return {
        schema: BRIDGE_SCHEMA,
        unknownPolicy: UNKNOWN_POLICY,
        evidenceKind: normalized.evidenceKind,
        occluded: normalized.occluded,
        trackerState: normalized.trackerState,
        hudDetected: normalized.hudDetected,
        gold: normalized.gold,
        level: normalized.level,
        hp: normalized.hp,
        stage: normalized.stage,
        xp: normalized.xp,
        advice: result.advisory,
      }
    },
    getSession() {
      return session
    },
    reset() {
      session = createAdvisorySession(options)
      activeEvidenceKind = options.evidence_kind ?? "unknown"
      return session
    },
  })
}

function firstDefined(object, keys) {
  for (const key of keys) {
    if (object[key] !== undefined && object[key] !== null) return object[key]
  }
  return null
}

function rejectHoldoutMetadata(value, seen = new Set()) {
  if (typeof value === "string") {
    if (/holdout[-_]sealed/i.test(value)) {
      throw new TypeError("holdout-sealed metadata is not allowed")
    }
    return
  }
  if (typeof value === "symbol") {
    if (value.description && /holdout[-_]sealed/i.test(value.description)) {
      throw new TypeError("holdout-sealed metadata is not allowed")
    }
    return
  }
  if (!value || typeof value !== "object" || seen.has(value)) return
  seen.add(value)
  if (value instanceof Map) {
    for (const [key, nested] of value.entries()) {
      rejectHoldoutMetadata(key, seen)
      rejectHoldoutMetadata(nested, seen)
    }
    return
  }
  if (value instanceof Set) {
    for (const nested of value.values()) {
      rejectHoldoutMetadata(nested, seen)
    }
    return
  }
  for (const key of Reflect.ownKeys(value)) {
    rejectHoldoutMetadata(key, seen)
    rejectHoldoutMetadata(value[key], seen)
  }
}
