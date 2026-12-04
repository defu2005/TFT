import { replayRealtime } from "./realtimeReplay.js"

const ACTION_BY_EVENT = new Map([["buy", "buy"], ["buy_xp", "xp"], ["reroll", "roll"]])

function observedNumber(reading) {
  return reading?.status === "observed" && reading.evidence_ids?.length &&
    Number.isSafeInteger(reading.value) && reading.value >= 0 ? reading.value : null
}

function transactionOutcome(suggestion, event) {
  if (!suggestion) return "no_active_suggestion"
  if (suggestion.action !== ACTION_BY_EVENT.get(event.type)) return "different_action"
  const details = event.details ?? {}
  if (event.type === "buy") {
    const slot = observedNumber(details.shop_slot)
    if (slot === null || slot < 1 || slot > 5) return "unverified_details"
    if (slot !== suggestion.slot) return "different_slot"
    const identity = details.identity
    if (identity?.status === "observed" && identity.evidence_ids?.length && identity.value?.id &&
        identity.value.id !== suggestion.unitId) return "different_unit"
  }
  const price = observedNumber(details.price)
  const before = observedNumber(details.gold_before)
  const after = observedNumber(details.gold_after)
  const delta = before === null || after === null ? null : before - after
  if (price !== null && delta !== null && price !== delta) return "unverified_details"
  const cost = price ?? delta
  if (cost === null || cost < 0) return "unverified_details"
  return cost === suggestion.goldCost ? "matched" : "different_price"
}

export async function evaluateReplay(input, config, options = { speed: 0 }) {
  const summary = {
    dataKind: input.data_kind,
    vodId: input.source.vod_id,
    matchId: input.match.id ?? null,
    suggestions: Object.create(null),
    abstentions: Object.create(null),
    invalidations: Object.create(null),
    transactions: [],
  }
  const events = new Map(input.events.map(event => [event.id, event]))
  const count = (counts, key) => { counts[key] = (counts[key] ?? 0) + 1 }
  let active = null
  await replayRealtime(input, config, entry => {
    if (entry.type === "suggestion") {
      count(summary.suggestions, entry.action)
      active = entry
      return
    }
    if (entry.type === "abstain") {
      count(summary.abstentions, entry.reason)
    } else {
      count(summary.invalidations, entry.reason)
      const event = events.get(entry.eventId)
      if (event && ACTION_BY_EVENT.has(event.type)) {
        summary.transactions.push({
          eventId: event.id, frame: entry.at.frame, type: event.type,
          outcome: transactionOutcome(active, event), suggestionFrame: active?.at.frame ?? null,
        })
      }
    }
    active = null
  }, options)
  return summary
}
