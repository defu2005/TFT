import { buildProfile } from "../data/profileFile.js"
import { decide, SELL } from "./decide.js"

const BENCH_SIZE = 9
const textId = value => typeof value === "string" && value.trim().length > 0
const integer = (value, min = 0, max = 0x7fffffff) => Number.isSafeInteger(value) && value >= min && value <= max
const abstain = reason => ({ type: "abstain", reason })

function readRoster(reading, owner, zone, read) {
  const roster = read(reading)
  if (roster?.enumeration !== "complete" || read(roster.owner_id) !== owner || !Array.isArray(roster.units)) return null

  const units = []
  const tracks = new Set()
  const positions = new Set()
  for (const unit of roster.units) {
    const kind = read(unit?.kind)
    if (zone === "board" && ["summon", "clone", "monster"].includes(kind)) continue
    if (kind !== "champion") return null

    const id = read(unit.identity)?.id
    const star = read(unit.stars)
    if (!textId(id) || !integer(star, 1, 3) || !textId(unit.track_id) || tracks.has(unit.track_id)) return null
    tracks.add(unit.track_id)
    if (zone === "bench") {
      const position = read(unit.position)
      if (position?.zone !== "bench" || !integer(position.slot, 0, BENCH_SIZE - 1) || positions.has(position.slot)) return null
      positions.add(position.slot)
      units.push({ id, star, trackId: unit.track_id, slot: position.slot, items: unit.items })
    } else {
      units.push({ id, star, trackId: unit.track_id })
    }
  }
  return units
}

function readShop(readings, priorities, maxCost, read) {
  if (!Array.isArray(readings) || readings.length !== 5) return null
  const shop = []
  for (const reading of readings) {
    const slot = read(reading)
    if (slot?.kind === "empty") {
      shop.push(null)
      continue
    }
    const id = read(slot?.identity)?.id
    const cost = read(slot?.cost_tier)
    const price = read(slot?.price)
    if (slot?.kind !== "champion" || !textId(id) || !integer(cost, 1, maxCost) || !integer(price)) return null
    shop.push({ id, cost, price, priority: Object.hasOwn(priorities, id) ? priorities[id] : 0 })
  }
  return shop
}

// Offline review only. A review names the expendable unit in a single VOD snapshot and
// supplies a separately labelled pre-action sale value that is absent from VOD input v1.
export function reviewBenchSale(input, config, review) {
  if (review?.expendable !== true || !textId(review.snapshotId) || !textId(review.unitId) ||
      !textId(review.trackId) || !integer(review.benchSlot, 0, BENCH_SIZE - 1)) return abstain("sale_review_missing")
  const base = config?.profile?.base
  if (input?.schema_version !== "tft.vod.input.v1" || !["vod", "synthetic"].includes(input.data_kind) ||
      input.data_kind !== config?.dataKind || config.set !== "19" || config.profile?.set !== config.set ||
      ![base?.shopOdds, base?.poolCopies, base?.champsPerCost].every(Array.isArray) ||
      !Array.isArray(config.profile.patches) || !config.profile.patches.some(patch => patch?.version === config.patch)) {
    return abstain("patch_unconfirmed")
  }

  const snapshots = Array.isArray(input.snapshots) ? input.snapshots.filter(snapshot => snapshot?.id === review.snapshotId) : []
  const snapshot = snapshots?.[0]
  const at = snapshot?.at
  const { core, first_pts: firstPts } = input.source ?? {}
  if (snapshots.length !== 1 || !Number.isSafeInteger(at?.frame) || !Number.isSafeInteger(at?.pts) ||
      !Number.isSafeInteger(firstPts) || !Number.isSafeInteger(core?.start_frame) || !Number.isSafeInteger(core?.end_frame_exclusive) ||
      at.frame < core.start_frame || at.frame >= core.end_frame_exclusive || at.pts < firstPts) {
    return abstain("snapshot_unconfirmed")
  }

  if (!Array.isArray(input.evidence) || input.evidence.some(item => !textId(item?.id))) return abstain("evidence_unconfirmed")
  const evidence = new Map(input.evidence.map(item => [item.id, item]))
  if (evidence.size !== input.evidence.length) return abstain("evidence_unconfirmed")
  const proof = new Set()
  function read(reading, metadata = false) {
    if (reading?.status !== "observed" || reading.value == null || !Array.isArray(reading.evidence_ids)) return null
    const accepted = reading.evidence_ids.filter(id => {
      const item = evidence.get(id)
      if (item?.kind === "reference") return metadata
      if (item?.kind !== "frame") return false
      return item.at?.frame === at.frame && item.at?.pts === at.pts ||
        metadata && item.at?.frame <= at.frame && item.at?.pts <= at.pts
    })
    if (!accepted.length) return null
    for (const id of accepted) proof.add(id)
    return reading.value
  }

  if (read(input.match?.set, true) !== config.set || read(input.match?.patch, true) !== config.patch) return abstain("patch_unconfirmed")
  if (read(snapshot.view) !== "self" || read(snapshot.phase) !== "planning") return abstain("not_self_planning")
  const owner = input.match.pov_player_id
  const { self } = snapshot
  const board = textId(owner) && readRoster(self?.board, owner, "board", read)
  const reserves = textId(owner) && readRoster(self?.bench, owner, "bench", read)
  if (!board || reserves?.length !== BENCH_SIZE || board.some(unit => reserves.some(reserve => reserve.trackId === unit.trackId))) {
    return abstain("full_roster_unconfirmed")
  }
  const selected = reserves.find(unit => unit.slot === review.benchSlot)
  if (selected.id !== review.unitId || selected.trackId !== review.trackId) return abstain("reviewed_unit_mismatch")
  const equippedItems = read(selected.items)
  if (selected.star !== 1 || !Array.isArray(equippedItems) || equippedItems.length !== 0 ||
      board.some(unit => unit.id === selected.id) || reserves.some(unit => unit !== selected && unit.id === selected.id)) {
    return abstain("bench_unit_protected")
  }

  const sellValue = read(review.sellValue)
  if (!integer(sellValue, 1)) return abstain("sale_value_unobserved")

  const priorities = config.priorities ?? {}
  const contexts = config.rollContext ?? {}
  const rollTarget = Object.hasOwn(contexts, snapshot.id) ? contexts[snapshot.id] : null
  if ((Object.hasOwn(priorities, selected.id) && priorities[selected.id] > 0) || rollTarget?.id === selected.id) {
    return abstain("bench_unit_protected")
  }
  if (Object.values(priorities).some(priority => !Number.isFinite(priority) || priority <= 0)) return abstain("invalid_priorities")

  const profile = buildProfile(config.profile, config.patch)
  const gold = read(self.gold)
  const level = read(self.level)
  const hp = read(self.hp)
  const stage = read(snapshot.stage)
  if (!integer(gold) || !integer(level, 1) || !profile.shopOdds[level] || !integer(hp, 1) || !integer(stage, 1)) {
    return abstain("economy_unobserved")
  }
  const shop = readShop(self.shop, priorities, profile.maxCost, read)
  if (!shop) return abstain("shop_unobserved")
  const bench = Array(BENCH_SIZE)
  for (const unit of reserves) {
    bench[unit.slot] = { id: unit.id, star: unit.star }
  }
  bench[review.benchSlot].sellValue = sellValue

  // Rate this sale as a way to free a slot for the current shop. XP and roll
  // are outside this review, and the chosen sale may not fund the purchase.
  const trace = []
  const out = decide({ gold, level, hp, stage, shop, board, bench, xpGoldRequired: null }, {}, trace, undefined, profile)
  if (out.action !== SELL || out.bench !== review.benchSlot) return abstain("no_blocked_affordable_purchase")
  const scored = trace.find(entry => entry.action === "sell" && entry.bench === out.bench)
  return { type: "candidate", action: "sell", at, snapshotId: snapshot.id, benchSlot: out.bench,
    trackId: selected.trackId, unitId: selected.id, goldGain: sellValue,
    makesRoomFor: scored.makesRoomFor, evidenceIds: [...proof] }
}
