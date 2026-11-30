import { createHash } from "node:crypto"
import { lstatSync, readFileSync } from "node:fs"

const sizeLimit = 4 * 1024 * 1024

function requireCatalog(condition, message) {
  if (!condition) throw new Error("HUD shop knowledge: " + message)
}

function readCatalog(path, set, requireBuild = false) {
  const stat = lstatSync(path)
  requireCatalog(stat.isFile() && stat.size <= sizeLimit, "expected a bounded local catalog")
  const bytes = readFileSync(path)
  requireCatalog(bytes.length === stat.size, "catalog changed while reading")
  const content = JSON.parse(bytes.toString("utf8"))
  requireCatalog(typeof set === "string" && Number.isInteger(content?.set) && String(content.set) === set &&
    Array.isArray(content.champions) && content.champions.length > 0 &&
    typeof content.source === "string" && content.source.trim() &&
    (!requireBuild || (typeof content.contentVersion === "string" && content.contentVersion.trim())),
  "catalog requires matching set, champion list and provenance")
  const champions = new Map()
  for (const entry of content.champions) {
    requireCatalog(typeof entry?.id === "string" && /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(entry.id) &&
      typeof entry.name === "string" && entry.name.trim() && Number.isInteger(entry.cost) && entry.cost > 0 &&
      !champions.has(entry.id), "invalid or duplicate catalog champion")
    champions.set(entry.id, {name: entry.name.trim().normalize("NFC").toLowerCase(), tier: entry.cost})
  }
  return {champions, source: content.source, contentVersion: content.contentVersion ?? null,
    sha256: createHash("sha256").update(bytes).digest("hex")}
}

function identify(slot, raw, hud, roster) {
  if (!slot || slot.kind === "unknown") return {status: "unknown_slot"}
  if (slot.kind === "empty") return {status: "empty_slot"}
  if (slot.kind === "offer") return {status: "special_offer"}
  const collector = hud.get(slot.id)
  const canonical = roster.get(slot.id)
  if (!collector || !canonical) return {status: "unknown_catalog_id"}
  if (collector.name !== canonical.name || collector.tier !== canonical.tier) {
    return {status: "catalog_conflict"}
  }
  if (raw?.cost == null) return {status: "collector_tier_missing"}
  if (raw.cost !== canonical.tier) return {status: "collector_tier_conflict"}
  return {status: "candidate", tier: canonical.tier}
}

export function createHudShopKnowledgeAudit({hudCatalog, roster}, set, patch) {
  const hud = readCatalog(hudCatalog, set)
  const canonical = readCatalog(roster, set, true)
  const {champions: hudEntries, ...hudProvenance} = hud
  const {champions: rosterEntries, ...rosterProvenance} = canonical
  const slotCounts = Object.fromEntries([
    "unknown_slot", "empty_slot", "special_offer", "unknown_catalog_id", "catalog_conflict",
    "collector_tier_missing", "collector_tier_conflict", "candidate",
  ].map(status => [status, 0]))
  const examples = {}
  let shopSupportedFrames = 0
  let completeCandidateShopFrames = 0
  let candidateSlotsWithPrice = 0
  let priceDiffersFromTier = 0
  let candidateSlotsWithoutPrice = 0

  function record(frame, rawSlots) {
    if (frame.fields.shop.status === "unsupported") return
    shopSupportedFrames++
    const observed = frame.fields.shop.value
    let allReady = true
    for (let position = 0; position < 5; position++) {
      const slot = observed?.[position]
      const {status, tier} = identify(slot, rawSlots?.[position], hudEntries, rosterEntries)
      slotCounts[status]++
      const priced = slot?.price != null
      allReady &&= status === "empty_slot" || (status === "candidate" && priced)
      if (status === "candidate") {
        candidateSlotsWithPrice += Number(priced)
        candidateSlotsWithoutPrice += Number(!priced)
        priceDiffersFromTier += Number(priced && slot.price !== tier)
      }
      if (["unknown_slot", "empty_slot"].includes(status) || (status === "candidate" && (!priced || slot.price === tier))) {
        continue
      }
      const key = status === "candidate" ? "price_differs_from_tier" : status
      examples[key] ??= {evidenceId: frame.source.evidenceId, sequence: frame.sequence,
        slot: position + 1, id: slot?.id ?? null, price: slot?.price ?? null, tier: tier ?? null}
    }
    completeCandidateShopFrames += Number(allReady)
  }

  function summary() {
    return {schema: "tft.hud-shop-knowledge.audit.v1", set, declaredPatch: patch,
      catalogPatchVerified: false, hud: hudProvenance, roster: rosterProvenance,
      shopSupportedFrames, completeCandidateShopFrames, slotCounts,
      candidateSlotsWithPrice, candidateSlotsWithoutPrice, priceDiffersFromTier, examples}
  }

  return {record, summary}
}
