import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import { performance } from "node:perf_hooks"
import { buildProfile } from "../data/profileFile.js"
import { BUY_XP_COST, REROLL_COST, XP_PER_PURCHASE } from "../data/profile.js"
import { decide, ROLL, XP } from "../engine/decide.js"
import { isFrameEvidenceAt } from "../data/vodFrame.js"

const catalogBytes = readFileSync(new URL("../data/set19-hud.json", import.meta.url))
const catalogHash = createHash("sha256").update(catalogBytes).digest("hex")
const catalog = JSON.parse(catalogBytes)
const catalogById = new Map(catalog.champions.map(entry => [entry.id, entry]))

const SCHEMA = "tft.training.example.v1"
const SPLITS = ["train", "validation", "test", "synthetic"]
const ACTIONS = ["buy_xp", "reroll"]
const FEATURE_NAMES = ["bias", "gold", "hp", "level", "stage", "xp_remaining_fraction", "reroll_free", "rule_score_difference"]
const REFERENCE_WEIGHTS = [0.1, -0.2, -0.4, 0.3, 0.1, -0.2, 0.3, -0.4]
const REFERENCE_CASES = [
  { ranking: ACTIONS, vector: [1, 0.4, 0.2, 0.6, 0.4, 0.25, 1, -0.3] },
  { ranking: ACTIONS, vector: [1, 0.6, 0.9, 0.6, 0.4, 0.05, 0, 0.5] },
]
const observed = reading => reading?.status === "observed" ? reading.value : null
const integer = (value, minimum = 0) => Number.isSafeInteger(value) && value >= minimum && value <= 0x7fffffff
const nonempty = value => typeof value === "string" && value.length > 0

function prepareConfig(config) {
  const base = config?.profile?.base
  if (config?.set !== "19" || config.profile?.set !== config.set ||
    ![base?.shopOdds, base?.poolCopies, base?.champsPerCost].every(Array.isArray) ||
    !config.profile.patches?.some(patch => patch.version === config.patch)) {
    throw Error("expected an explicit matching Set 19 profile and patch")
  }
  const profile = buildProfile(config.profile, config.patch)
  const { target = null, xpThresholdsByLevel = {}, levelUpReserveGold } = config
  if (levelUpReserveGold !== undefined && !integer(levelUpReserveGold)) throw Error("invalid XP reserve")
  if (!xpThresholdsByLevel || typeof xpThresholdsByLevel !== "object" || Array.isArray(xpThresholdsByLevel) ||
    Object.entries(xpThresholdsByLevel).some(([level, xp]) => !integer(Number(level), 1) || !integer(xp, 1))) {
    throw Error("invalid XP thresholds by level")
  }
  if (target && (!nonempty(target.id) || !integer(target.cost, 1) || target.cost > profile.maxCost ||
    !integer(target.copiesLeft, 1) || target.copiesLeft > profile.poolCopies[target.cost] ||
    !integer(target.champsAtCost, 1) || target.champsAtCost > profile.champsPerCost[target.cost] ||
    !Number.isFinite(target.priority) || target.priority <= 0 || target.priority > 100)) {
    throw Error("invalid fixed reroll target")
  }
  return { profile, set: config.set, patch: config.patch, target, xpThresholdsByLevel, levelUpReserveGold }
}

function catalogWitnesses(provenance, config) {
  const at = provenance.before_at
  if (String(catalog.set) !== config.set || catalog.patch !== config.patch ||
      !integer(at?.frame) || !Number.isSafeInteger(at?.pts) || !Array.isArray(provenance.evidence)) return null
  const sources = new Map(provenance.evidence.map(entry => [entry?.id, entry]))
  if (sources.size !== provenance.evidence.length) return null
  const frames = new Set()
  const references = new Set()
  for (const [id, source] of sources) {
    if (isFrameEvidenceAt(source, at)) frames.add(id)
    if (source?.kind === "reference" && source.locator === "src/data/set19-hud.json" && source.sha256 === catalogHash) {
      references.add(id)
    }
  }

  return function witnessed(path, needsCatalog) {
    const ids = provenance.feature_evidence?.[path]
    return Array.isArray(ids) && ids.some(id => frames.has(id)) &&
      (!needsCatalog || ids.some(id => references.has(id))) &&
      ids.every(id => frames.has(id) || needsCatalog && references.has(id))
  }
}

function readOrdinaryShop(slots, config, provenance) {
  if (!Array.isArray(slots) || slots.length !== 5) return null
  const shop = []
  let witnessed
  for (const [index, reading] of slots.entries()) {
    const slot = observed(reading)
    if (slot?.kind === "empty") {
      shop.push(null)
      continue
    }
    const price = observed(slot?.price)
    if (slot?.kind !== "champion" || !integer(price)) return null

    let id = observed(slot.identity)?.id
    let cost = observed(slot.cost_tier)
    if (slot.identity?.status === "inferred" && slot.cost_tier?.status === "inferred") {
      const identity = slot.identity.value
      const entry = catalogById.get(identity?.id)
      if (!entry || identity.display_name !== entry.name || slot.cost_tier.value !== entry.cost) return null

      witnessed ??= catalogWitnesses(provenance, config)
      const path = `self.shop.${index}`
      if (!witnessed?.(path, false) || !witnessed(`${path}.value.price`, false) ||
          !witnessed(`${path}.value.identity`, true) || !witnessed(`${path}.value.cost_tier`, true)) return null
      id = entry.id
      cost = entry.cost
    }
    if (!nonempty(id) || !integer(cost, 1) || cost > config.profile.maxCost) return null
    shop.push({ id, cost, price })
  }
  return shop
}

function observedBenchVacancy(reading, owner) {
  const bench = observed(reading)
  if (bench?.enumeration !== "complete" || !nonempty(owner) || observed(bench.owner_id) !== owner ||
    !Array.isArray(bench.units) || bench.units.length >= 9) return false
  const occupied = new Set()
  for (const unit of bench.units) {
    const position = observed(unit.position)
    if (observed(unit.kind) !== "champion" || position?.zone !== "bench" || !integer(position.slot) ||
      position.slot >= 9 || occupied.has(position.slot)) return false
    occupied.add(position.slot)
  }
  return true
}

function isSelfPlanning(features) {
  return observed(features?.phase) === "planning" && observed(features?.view) === "self"
}

function readEconomy(features, config) {
  const gold = observed(features?.self?.gold)
  const hp = observed(features?.self?.hp)
  const level = observed(features?.self?.level)
  const stage = observed(features?.stage)
  if (!integer(gold) || !integer(hp) || !integer(level, 1) || !config.profile.shopOdds[level] || !integer(stage, 1)) return null
  return { gold, hp, level, stage }
}

function xpGoldCost(xp, level, config) {
  const threshold = config.patch === "19.1" && level === 7 ? 60 : config.xpThresholdsByLevel[level]
  if (!integer(xp?.current) || !integer(xp?.needed, 1) || xp.current >= xp.needed ||
      threshold !== undefined && xp.needed !== threshold) return null
  return Math.ceil((xp.needed - xp.current) / XP_PER_PURCHASE) * BUY_XP_COST
}

function engineCandidates(row, config) {
  const { provenance, features } = row
  const invalid = reason => ({ ranking: [], mechanical: [], vector: null, reason })
  if (observed(provenance.set) !== config.set || observed(provenance.patch) !== config.patch) return invalid("patch_unconfirmed")
  if (!isSelfPlanning(features)) return invalid("not_self_planning")
  const state = readEconomy(features, config)
  if (!state) return invalid("economy_unobserved")
  const { gold, hp, level, stage } = state
  const { self } = features

  const mechanical = []
  const xp = observed(self.xp)
  const xpGold = xpGoldCost(xp, level, config)
  if (xpGold !== null && gold >= BUY_XP_COST) mechanical.push("buy_xp")

  const price = observed(self.reroll_price)
  if ((price === 0 || price === REROLL_COST) && gold >= price) mechanical.push("reroll")

  const ranking = []
  let xpScore = 0
  if (mechanical.includes("buy_xp")) {
    const xpGoldRequired = config.levelUpReserveGold === undefined ? undefined : xpGold + config.levelUpReserveGold
    const result = decide({ ...state, xpGoldRequired }, {}, null, undefined, config.profile)
    if (result.action === XP) {
      xpScore = result.score
      ranking.push("buy_xp")
    }
  }

  let rollScore = 0
  if (mechanical.includes("reroll") && config.target && observedBenchVacancy(self.bench, provenance.pov_player_id)) {
    const shop = readOrdinaryShop(self.shop, config, provenance)
    if (shop) {
      const result = decide({ ...state, shop, xpGoldRequired: null, target: config.target,
        freeRolls: price === 0 ? 1 : 0 }, {}, null, undefined, config.profile)
      if (result.action === ROLL) {
        rollScore = result.score
        if (rollScore > xpScore) ranking.unshift("reroll")
        else ranking.push("reroll")
      }
    }
  }
  const vector = ranking.length === 2 ? [
    1, Math.min(gold, 100) / 100, Math.min(hp, 100) / 100, level / 11, Math.min(stage, 9) / 9,
    (xp.needed - xp.current) / xp.needed, Number(price === 0), Math.tanh(rollScore - xpScore),
  ] : null
  return { ranking, mechanical, vector, reason: ranking.length ? null : "no_engine_candidate" }
}

export function assessCandidates(row, config) {
  return engineCandidates(row, prepareConfig(config))
}

function validateRows(rows) {
  const uniqueIds = new Set()
  const identities = new Map()
  for (const row of rows) {
    const source = row?.provenance
    if (row?.schema_version !== SCHEMA || !SPLITS.includes(row.split) || !nonempty(row.id) ||
      !nonempty(source?.group_id) || source.data_kind !== (row.split === "synthetic" ? "synthetic" : "vod")) {
      throw Error(`invalid training example or provenance: ${row?.id ?? "missing ID"}`)
    }
    if (uniqueIds.has(row.id)) throw Error(`duplicate example: ${row.id}`)
    uniqueIds.add(row.id)
    for (const field of ["group_id", "vod_id", "match_id", "media_sha256"]) {
      const value = source[field]
      if (!nonempty(value)) continue
      const key = `${field}:${value}`
      const previous = identities.get(key)
      if (previous && previous !== row.split) throw Error(`split leakage for ${key}: ${previous} vs ${row.split}`)
      identities.set(key, row.split)
    }
  }
}

function probabilityReroll(vector, weights) {
  let logit = 0
  for (let index = 0; index < weights.length; index++) logit += vector[index] * weights[index]
  return 1 / (1 + Math.exp(-logit))
}

function fitRanker(training) {
  const cases = training.filter(item => item.candidates.vector && item.observedScoped)
  const groups = new Set(cases.map(({ row }) => row.provenance.group_id))
  const reroll = cases.filter(({ row }) => row.label.action === "reroll").length
  const fit = { n: cases.length, groups: groups.size, labels: { reroll, buy_xp: cases.length - reroll } }
  if (!reroll || reroll === cases.length || groups.size < 2) {
    return { ...fit, status: "unavailable", reason: "need both observed actions and two train groups with both engine candidates" }
  }
  const weights = Array(FEATURE_NAMES.length).fill(0)
  const epochs = 240
  const learningRate = 0.4
  const l2 = 0.02
  for (let epoch = 0; epoch < epochs; epoch++) {
    const gradient = Array(weights.length).fill(0)
    for (const { row, candidates } of cases) {
      const error = probabilityReroll(candidates.vector, weights) - Number(row.label.action === "reroll")
      for (let index = 0; index < gradient.length; index++) gradient[index] += error * candidates.vector[index]
    }
    for (let index = 0; index < weights.length; index++) {
      weights[index] -= learningRate * (gradient[index] / cases.length + (index === 0 ? 0 : l2 * weights[index]))
    }
  }
  return { ...fit, status: "fitted", featureNames: FEATURE_NAMES, weights, epochs, learningRate, l2 }
}

function modelRanking(candidates, weights) {
  if (candidates.vector === null) return candidates.ranking
  const score = probabilityReroll(candidates.vector, weights)
  if (score === 0.5) return candidates.ranking
  return score > 0.5 ? ["reroll", "buy_xp"] : ACTIONS
}

const fraction = (count, n) => n === 0 ? null : count / n

function evaluateRankings(cases, rank) {
  const labelled = cases.filter(item => item.observedScoped)
  let proposed = 0
  let valid = 0
  let matched = 0
  let reciprocalRanks = 0
  for (const item of labelled) {
    const ranking = rank(item.candidates)
    if (ranking.length) {
      proposed++
      if (item.candidates.mechanical.includes(ranking[0])) valid++
    }
    const index = ranking.indexOf(item.row.label.action)
    if (index === 0) matched++
    if (index >= 0) reciprocalRanks += 1 / (index + 1)
  }
  const n = labelled.length
  return { n, proposed, valid, abstentions: n - proposed, actionValidity: fraction(valid, proposed),
    abstentionRate: fraction(n - proposed, n), top1: fraction(matched, n), mrr: fraction(reciprocalRanks, n) }
}

function candidateDiagnostics(cases) {
  const abstentionReasons = {}
  let proposed = 0
  let valid = 0
  for (const { candidates } of cases) {
    const [action] = candidates.ranking
    if (action) {
      proposed++
      if (candidates.mechanical.includes(action)) valid++
    } else {
      const reason = candidates.reason
      abstentionReasons[reason] = (abstentionReasons[reason] ?? 0) + 1
    }
  }
  return { n: cases.length, proposed, valid, abstentions: cases.length - proposed,
    actionValidity: fraction(valid, proposed), abstentionRate: fraction(cases.length - proposed, cases.length), abstentionReasons }
}

// Count acquisition prerequisites independently of the strict candidate and fit path.
function inputReadiness(cases, config) {
  const counts = { rows: 0, observedPatch: 0, matchingInferredPatch: 0, selfPlanning: 0, economy: 0,
    affordableXp: 0, affordableRoll: 0, ordinaryShop: 0, ownedBenchVacancy: 0,
    fixedRollTarget: Boolean(config.target), bothActionInputsExceptPatch: 0 }

  for (const { row, observedScoped } of cases) {
    if (!observedScoped) continue
    const { provenance, features } = row
    const { set, patch } = provenance
    const observedPatch = observed(set) === config.set && observed(patch) === config.patch
    const matchingInferredPatch = !observedPatch && set?.value === config.set && patch?.value === config.patch &&
      [set, patch].every(reading => ["observed", "inferred"].includes(reading.status))
    const self = features?.self
    const gold = observed(self?.gold)
    const level = observed(self?.level)
    const price = observed(self?.reroll_price)
    const selfPlanning = isSelfPlanning(features)
    const economy = readEconomy(features, config) !== null
    const affordableXp = integer(gold, BUY_XP_COST) && integer(level, 1) &&
      xpGoldCost(observed(self?.xp), level, config) !== null
    const affordableRoll = integer(gold) && (price === 0 || price === REROLL_COST) && gold >= price
    const ordinaryShop = readOrdinaryShop(self?.shop, config, provenance) !== null
    const ownedBenchVacancy = observedBenchVacancy(self?.bench, provenance.pov_player_id)
    const bothActionInputsExceptPatch = selfPlanning && economy && affordableXp && affordableRoll &&
      ordinaryShop && ownedBenchVacancy && counts.fixedRollTarget

    counts.rows++
    for (const [field, present] of Object.entries({ observedPatch, matchingInferredPatch, selfPlanning, economy,
      affordableXp, affordableRoll, ordinaryShop, ownedBenchVacancy, bothActionInputsExceptPatch })) {
      if (present) counts[field]++
    }
  }
  return counts
}

function summarizeHeldout(cases, fit, config) {
  const observed = cases.filter(item => item.observedScoped)
  const found = observed.filter(item => item.candidates.ranking.includes(item.row.label.action))
  const competitive = observed.filter(item => item.candidates.vector !== null)
  const uniformTop1 = found.reduce((sum, item) => sum + 1 / item.candidates.ranking.length, 0)
  const uniformMrr = found.reduce((sum, item) => sum + (item.candidates.ranking.length === 2 ? 0.75 : 1), 0)
  const rankModel = candidates => modelRanking(candidates, fit.weights)
  return {
    rows: cases.length, groups: new Set(cases.map(({ row }) => row.provenance.group_id)).size,
    observedScoped: observed.length, inferredScoped: cases.filter(item => item.inferredScoped).length,
    outOfScope: cases.filter(item => !ACTIONS.includes(item.row.label?.action)).length,
    observedGroups: new Set(observed.map(({ row }) => row.provenance.group_id)).size,
    labelCandidateCoverage: fraction(found.length, observed.length),
    competitiveRows: competitive.length,
    engineInputDiagnostics: candidateDiagnostics(cases),
    inputReadiness: inputReadiness(cases, config),
    engine: evaluateRankings(cases, candidates => candidates.ranking),
    ranker: fit.weights ? evaluateRankings(cases, rankModel) : null,
    uniform: { top1: fraction(uniformTop1, observed.length), mrr: fraction(uniformMrr, observed.length) },
  }
}

function benchmark(cases, iterations, run) {
  if (!cases.length || iterations === 0) return { n: 0, cases: cases.length, p50Ms: null, p95Ms: null }
  const samples = []
  let rerollTopCount = 0
  for (let index = 0; index < iterations; index++) {
    const item = cases[index % cases.length]
    const start = performance.now()
    const ranking = run(item)
    samples.push(performance.now() - start)
    if (ranking[0] === "reroll") rerollTopCount++
  }
  samples.sort((left, right) => left - right)
  return { n: samples.length, cases: Math.min(cases.length, iterations), rerollTopCount,
    p50Ms: samples[Math.ceil(samples.length * 0.50) - 1], p95Ms: samples[Math.ceil(samples.length * 0.95) - 1] }
}

export function evaluateDataset(rows, configuration, { iterations = 1000 } = {}) {
  if (!integer(iterations)) throw Error("iterations must be a non-negative safe integer")
  validateRows(rows)
  const config = prepareConfig(configuration)
  const splits = Object.fromEntries(SPLITS.map(split => [split, []]))
  for (const row of rows) {
    const scoped = ACTIONS.includes(row.label?.action)
    if (row.split === "synthetic") {
      splits.synthetic.push(row)
      continue
    }
    splits[row.split].push({ row, candidates: engineCandidates(row, config),
      observedScoped: scoped && row.label.status === "observed", inferredScoped: scoped && row.label.status === "inferred" })
  }
  const fit = fitRanker(splits.train)
  const heldout = [...splits.validation, ...splits.test]
  const competitive = fit.weights ? heldout.filter(item => item.observedScoped && item.candidates.vector !== null) : []
  return {
    fit,
    trainingInput: { rows: splits.train.length, groups: new Set(splits.train.map(({ row }) => row.provenance.group_id)).size,
      observedScoped: splits.train.filter(item => item.observedScoped).length, engine: candidateDiagnostics(splits.train),
      inputReadiness: inputReadiness(splits.train, config) },
    heldout: { validation: summarizeHeldout(splits.validation, fit, config), test: summarizeHeldout(splits.test, fit, config) },
    syntheticRows: splits.synthetic.length,
    latency: {
      engineCandidates: benchmark(heldout, iterations, ({ row }) => engineCandidates(row, config).ranking),
      rankerScoring: benchmark(competitive, iterations, ({ candidates }) => modelRanking(candidates, fit.weights)),
      engineMatchedCases: benchmark(competitive, iterations, ({ row }) => engineCandidates(row, config).ranking),
      referenceScoring: benchmark(REFERENCE_CASES, iterations, candidates => modelRanking(candidates, REFERENCE_WEIGHTS)),
      rankerWithCandidates: benchmark(competitive, iterations, ({ row }) => modelRanking(engineCandidates(row, config), fit.weights)),
    },
  }
}
