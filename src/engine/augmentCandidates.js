// Enumerate observed actions on one current panel so a policy can score them independently.
export function augmentCandidates(observation, context) {
  if (!observation || !context || !Number.isSafeInteger(observation.frame) || observation.frame < 0 ||
      !Number.isSafeInteger(observation.pts) || observation.frame !== context.frame || observation.pts !== context.pts ||
      !Array.isArray(observation.timeBase) || observation.timeBase.length !== 2 ||
      !observation.timeBase.every((tick, index) => Number.isSafeInteger(tick) && tick > 0 && tick === context.timeBase?.[index]) ||
      context.view !== "self" || context.phase !== "occluded" || context.eligible !== false ||
      context.reason !== "augment_offer") return []

  const offer = observation.augmentOffer
  if (offer?.status !== "observed" || !Array.isArray(offer.value) || offer.value.length !== 3 ||
      !Array.isArray(offer.evidence_ids) || !offer.evidence_ids.length) return []
  const evidenceIds = new Set(offer.evidence_ids.filter(id => typeof id === "string" && id.trim()))
  function reported(reading) {
    if (reading?.status !== "observed" || !Array.isArray(reading.evidence_ids)) return []
    return reading.evidence_ids.filter(id => evidenceIds.has(id))
  }
  return offer.value.flatMap((entry, index) => {
    const source = reported(entry?.identity)
    const identity = entry?.identity?.value
    if (!source.length || typeof identity?.display_name !== "string" || !identity.display_name.trim()) return []
    const args = { slot: index + 1, identity }
    const select = { action: "augment_selection", ...args, evidenceIds: source }
    const button = reported(entry.reroll_available)
    if (entry.reroll_available?.value !== true || !button.length) return [select]
    return [select, { action: "augment_reroll", ...args, evidenceIds: [...new Set([...source, ...button])] }]
  })
}
