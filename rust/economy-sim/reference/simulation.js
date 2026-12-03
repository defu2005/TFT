import { BUY_XP_COST, DEFAULT_PROFILE, REROLL_COST } from "../../../src/data/profile.js"
import { interestGold } from "../../../src/engine/odds.js"

export const ARMS = ["hold", "roll", "level_then_roll"]

// This profile is deliberately labeled synthetic. Its base odds are the repo's
// default table, and its scenario generation does not reconstruct actual matches.
export const PROFILE = {
  label: "synthetic-default-profile",
  odds: DEFAULT_PROFILE.shopOdds,
  poolCopies: DEFAULT_PROFILE.poolCopies,
  championsPerTier: DEFAULT_PROFILE.champsPerCost,
  xpPerBuy: 4,
  xpCost: BUY_XP_COST,
  refreshCost: REROLL_COST,
  shopSize: 5,
  reserve: 30,
  scenarioReserve: 30,
}

export function rngFor(seed, scenario, trial) {
  let state = seed ^ Math.imul(scenario + 1, 0x9e3779b1) ^ Math.imul(trial + 2, 0x85ebca77)
  return () => {
    state = (state + 0x6d2b79f5) | 0
    let value = Math.imul(state ^ (state >>> 15), state | 1)
    value ^= value + Math.imul(value ^ (value >>> 7), value | 61)
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296
  }
}

function pickTier(odds, draw) {
  let cumulative = 0
  let lastEligible = 0
  for (let tier = 1; tier <= odds.length; tier++) {
    if (odds[tier - 1] > 0) lastEligible = tier
    cumulative += odds[tier - 1]
    if (draw < cumulative) return tier
  }
  return lastEligible
}

// The target is the only unit these policies purchase. The remaining copies in
// its tier can therefore be aggregated. All other tiers yield non-target offers.
export function countTargets(level, targetTier, available, others, rng, profile = PROFILE) {
  let targets = 0
  for (let slot = 0; slot < profile.shopSize; slot++) {
    const tier = pickTier(profile.odds[level], rng())
    const copyDraw = rng()
    if (tier !== targetTier || available === 0) continue
    if (copyDraw * (available + others) < available) {
      available--
      targets++
    } else {
      others--
    }
  }
  return targets
}

export function makeScenario(seed, id, profile = PROFILE) {
  const rng = rngFor(seed, id, -1)
  const level = 5 + id % 4
  const targetTier = 1 + Math.floor(id / 4) % 4
  const need = 1 + Math.floor(id / 16) % 3
  const poolPressure = ["open", "contested", "depleted"][Math.floor(id / 48) % 3]
  const xpRemaining = 1 + Math.floor(rng() * 12)
  const xpSpend = Math.ceil(xpRemaining / profile.xpPerBuy) * profile.xpCost
  // Reserve enough for the common opening purchases and the level option.
  const gold = Math.max(30 + Math.floor(rng() * 31), profile.scenarioReserve + xpSpend + need * targetTier)
  const poolCopies = profile.poolCopies[targetTier]
  const available = poolPressure === "depleted" ? Math.floor(rng() * need) :
    poolPressure === "contested" ? need + Math.floor(rng() * 4) : poolCopies - need
  const others = Math.floor((profile.championsPerTier[targetTier] - 1) * poolCopies * (0.7 + rng() * 0.3))
  const currentTargets = countTargets(level, targetTier, available, others, rng, profile)
  return { id, level, gold, targetTier, need, available, others, currentTargets, xpRemaining, poolPressure }
}

export function simulateArm(scenario, arm, rng, profile = PROFILE) {
  const price = scenario.targetTier
  const maxAffordable = Math.max(0, Math.floor((scenario.gold - profile.reserve) / price))
  let bought = Math.min(scenario.currentTargets, scenario.need, maxAffordable)
  let gold = scenario.gold - bought * price
  let level = scenario.level
  if (arm === "level_then_roll") {
    const spend = Math.ceil(scenario.xpRemaining / profile.xpPerBuy) * profile.xpCost
    if (gold - spend < profile.reserve) throw Error("level action is not affordable within reserve")
    gold -= spend
    level++
  }

  let refreshes = 0
  if (arm !== "hold") {
    while (bought < scenario.need && scenario.available > bought &&
           gold >= profile.reserve + profile.refreshCost + price) {
      gold -= profile.refreshCost
      refreshes++
      const offers = countTargets(level, price, scenario.available - bought, scenario.others, rng, profile)
      const purchases = Math.min(offers, scenario.need - bought, Math.floor((gold - profile.reserve) / price))
      gold -= purchases * price
      bought += purchases
    }
  }
  return {
    hit: Number(bought === scenario.need),
    copies: bought,
    gold,
    interest: interestGold(gold),
    level,
    refreshes,
  }
}

export function runScenario(seed, id, trials, profile = PROFILE) {
  const scenario = makeScenario(seed, id, profile)
  const arms = Object.fromEntries(ARMS.map(arm => [arm, {
    hit: 0, copies: 0, gold: 0, interest: 0, level: 0, refreshes: 0,
  }]))
  const pairedHit = { roll_vs_hold: { gain: 0, loss: 0 }, level_vs_roll: { gain: 0, loss: 0 } }
  for (let trial = 0; trial < trials; trial++) {
    const outcomes = Object.fromEntries(ARMS.map(arm => [
      arm, simulateArm(scenario, arm, rngFor(seed, id, trial), profile),
    ]))
    for (const arm of ARMS) {
      for (const key of Object.keys(arms[arm])) arms[arm][key] += outcomes[arm][key]
    }
    for (const [comparison, first, second] of [
      ["roll_vs_hold", "roll", "hold"], ["level_vs_roll", "level_then_roll", "roll"],
    ]) {
      const delta = outcomes[first].hit - outcomes[second].hit
      if (delta > 0) pairedHit[comparison].gain++
      if (delta < 0) pairedHit[comparison].loss++
    }
  }
  return { scenario, arms, pairedHit }
}
