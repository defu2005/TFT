import { readFileSync, writeFileSync } from "node:fs"
import {
  PROFILE, assertVendoredBody, batchDocument, countTargets, makeScenario, rngFor, runRows,
  runScenario, sha256, simulateArm,
} from "./kernel-ref.mjs"

assertVendoredBody()

const allOneTier = { ...PROFILE, odds: [null, [1], [1]], shopSize: 5 }
const example = {
  id: 0, level: 1, gold: 42, targetTier: 1, need: 3, available: 3,
  others: 0, currentTargets: 1, xpRemaining: 5, poolPressure: "open",
}
const seeds = [0, 1, 17, 20261201, 4294967295]
const ids = [0, 1, 2, 3, 4, 8, 12, 16, 32, 48, 96, 144, 27]
const runScenarioCases = []
for (const seed of seeds) {
  for (const id of ids) {
    runScenarioCases.push({ seed, id, trials: 4, result: runScenario(seed, id, 4) })
  }
}
runScenarioCases.push({ seed: 17, id: 27, trials: 16, result: runScenario(17, 27, 16) })

const rngCases = []
for (const seed of seeds) {
  for (const scenario of [0, 27, 48, 96]) {
    for (const trial of [-1, 0, 1, 15]) {
      const rng = rngFor(seed, scenario, trial)
      const draws = Array.from({ length: 8 }, () => {
        const draw = rng()
        const bits = draw * 4294967296
        if (!Number.isInteger(bits) || bits < 0 || bits > 0xffffffff) {
          throw Error(`RNG draw is not a uint32 / 2^32: ${draw}`)
        }
        return { draw, bits }
      })
      rngCases.push({ seed, scenario, trial, draws })
    }
  }
}

const zero = () => 0
const simulateCases = ["hold", "roll", "level_then_roll"].map(arm => ({
  name: `${arm}-zero-rng`,
  arm,
  rng: "zero",
  profile: "all-one-tier",
  scenario: example,
  result: simulateArm(example, arm, zero, allOneTier),
}))

const countCases = [
  { name: "pool-cap", level: 1, targetTier: 1, available: 2, others: 0, result: 2 },
  { name: "pool-empty", level: 1, targetTier: 1, available: 0, others: 0, result: 0 },
].map(item => ({
  ...item,
  rng: "zero",
  profile: "all-one-tier",
  result: countTargets(item.level, item.targetTier, item.available, item.others, zero, allOneTier),
}))

const lowProfile = { ...PROFILE, reserve: 20, scenarioReserve: 40 }
const highProfile = { ...PROFILE, reserve: 40, scenarioReserve: 40 }
const reserveCases = [0, 27, 48, 96, 144].map(id => {
  const scenario = makeScenario(17, id, lowProfile)
  if (JSON.stringify(scenario) !== JSON.stringify(makeScenario(17, id, highProfile))) {
    throw Error(`reserve sweep changed scenario ${id}`)
  }
  return {
    seed: 17,
    id,
    trial: 0,
    scenario,
    low: simulateArm(scenario, "roll", rngFor(17, id, 0), lowProfile),
    high: simulateArm(scenario, "roll", rngFor(17, id, 0), highProfile),
  }
})

const unaffordable = {
  id: 0, level: 5, gold: 30, targetTier: 1, need: 1, available: 10, others: 10,
  currentTargets: 0, xpRemaining: 5, poolPressure: "open",
}
let levelError = null
try {
  simulateArm(unaffordable, "level_then_roll", zero)
} catch (error) {
  levelError = error.message
}
if (levelError !== "level action is not affordable within reserve") {
  throw Error(`unexpected level error: ${levelError}`)
}

const depleted = makeScenario(17, 96)
if (depleted.poolPressure !== "depleted" || depleted.available !== 0 || depleted.currentTargets !== 0) {
  throw Error(`id 96 did not exhaust the pool: ${JSON.stringify(depleted)}`)
}
const contested = makeScenario(17, 48)
if (contested.poolPressure !== "contested") throw Error("id 48 is not contested")
const open = makeScenario(17, 0)
if (open.poolPressure !== "open" || open.currentTargets < 0) throw Error("id 0 is not an open shop")

const defaultBatch = batchDocument({
  seed: 20261201, from: 0, to: 200, trials: 8, rows: runRows(20261201, 0, 200, 8),
})
const reserveBatchRows = runRows(17, 0, 30, 4, lowProfile)
const reserveBatch = batchDocument({
  seed: 17, from: 0, to: 30, trials: 4, profile: lowProfile, rows: reserveBatchRows,
})

const fixture = {
  schema: "tft.economy-kernel.fixtures.v1",
  sourceCommit: "c80d2fd18f2c2e29b865b39162267b3a9d4bca6c",
  baseCommit: "013450a6d57ad766401660e6999fa92f99cceb42",
  synthetic: true,
  integerContract: "exact",
  rngAbsTolerance: 0,
  rngJsonAbsTolerance: 2 ** -52,
  unsupported: [
    "freeRolls: vòng lặp simulation.js không có lượt roll miễn phí và không có cờ refreshCost = 0 trong hồ sơ mặc định. Mỗi refresh trừ refreshCost (2). Không sinh fixture giả cho hành vi này.",
  ],
  supported: [
    "opening shop: currentTargets được mua trước refresh; hold có refreshes = 0",
    "pool cap: countTargets không trả nhiều hơn available; available = 0 thì không mua",
    "pool pressure: open (id 0), contested (id 48), depleted available 0 (id 96, need 1)",
    "reserve: reserve chặn mua và refresh; scenarioReserve chỉ đổi vàng lúc sinh, hai profile cùng scenarioReserve ra cùng scenario",
  ],
  rng: rngCases,
  runScenario: runScenarioCases,
  simulateArm: simulateCases,
  countTargets: countCases,
  reserveSweep: reserveCases,
  levelUnaffordable: { scenario: unaffordable, error: levelError },
  named: {
    openShop: open,
    contested,
    depletedEmpty: depleted,
    depletedRoll: simulateArm(depleted, "roll", rngFor(17, 96, 0)),
    openHold: simulateArm(open, "hold", rngFor(17, 0, 0)),
  },
  batchSha256: [
    { seed: defaultBatch.seed, from: 0, to: 200, trials: 8, reserve: 30, scenarioReserve: 30, rowsSha256: defaultBatch.rowsSha256 },
    { seed: 17, from: 0, to: 30, trials: 4, reserve: 20, scenarioReserve: 40, rowsSha256: reserveBatch.rowsSha256 },
  ],
}

const text = `${JSON.stringify(fixture, null, 2)}\n`
const path = new URL("../fixtures/parity.json", import.meta.url)
if (process.argv.includes("--check")) {
  const existing = readFileSync(path, "utf8").replace(/\r\n/g, "\n")
  if (existing !== text) {
    console.error(`fixture drift: generated sha256=${sha256(text)} bytes=${Buffer.byteLength(text)} file sha256=${sha256(existing)} bytes=${Buffer.byteLength(existing)}`)
    process.exitCode = 1
  } else {
    console.log(`fixture ok bytes=${Buffer.byteLength(text)} sha256=${sha256(text)} runCases=${runScenarioCases.length} rngCases=${rngCases.length}`)
  }
} else {
  writeFileSync(path, text)
  console.log(`wrote ${path.pathname} bytes=${Buffer.byteLength(text)} sha256=${sha256(text)} runCases=${runScenarioCases.length} rngCases=${rngCases.length}`)
}
