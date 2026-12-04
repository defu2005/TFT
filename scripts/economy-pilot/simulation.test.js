import assert from "node:assert/strict"
import test from "node:test"
import { countTargets, makeScenario, PROFILE, rngFor, runScenario, simulateArm } from "./simulation.js"

const allOneTier = { ...PROFILE, odds: [null, [1], [1]], shopSize: 5 }
const example = {
  level: 1, gold: 42, targetTier: 1, need: 3, available: 3,
  others: 0, currentTargets: 1, xpRemaining: 5,
}

test("one refresh cannot offer more target copies than the pool contains", () => {
  assert.equal(countTargets(1, 1, 2, 0, () => 0, allOneTier), 2)
  assert.equal(countTargets(1, 1, 0, 0, () => 0, allOneTier), 0)
})

test("arms account for the opening purchase, refreshes, XP spend and interest", () => {
  assert.deepEqual(simulateArm(example, "hold", () => 0, allOneTier),
    { hit: 0, copies: 1, gold: 41, interest: 4, level: 1, refreshes: 0 })
  assert.deepEqual(simulateArm(example, "roll", () => 0, allOneTier),
    { hit: 1, copies: 3, gold: 37, interest: 3, level: 1, refreshes: 1 })
  assert.deepEqual(simulateArm(example, "level_then_roll", () => 0, allOneTier),
    { hit: 0, copies: 2, gold: 30, interest: 3, level: 2, refreshes: 1 })
})

test("every generated arm respects the reserve and rerun order leaves results unchanged", () => {
  const first = runScenario(17, 27, 16)
  for (let id = 0; id < 150; id++) {
    const scenario = makeScenario(17, id)
    const roll = simulateArm(scenario, "roll", rngFor(17, id, 0))
    const level = simulateArm(scenario, "level_then_roll", rngFor(17, id, 0))
    assert.ok(roll.gold >= PROFILE.reserve && level.gold >= PROFILE.reserve)
    assert.ok(roll.copies <= scenario.available && level.copies <= scenario.available)
    assert.equal(level.level, scenario.level + 1)
  }
  assert.deepEqual(runScenario(17, 27, 16), first)
})

test("a reserve sweep compares the same states with different spend limits", () => {
  const low = { ...PROFILE, reserve: 20, scenarioReserve: 40 }
  const high = { ...PROFILE, reserve: 40, scenarioReserve: 40 }
  for (let id = 0; id < 150; id++) {
    const scenario = makeScenario(17, id, low)
    assert.deepEqual(makeScenario(17, id, high), scenario)
    const lowerReserve = simulateArm(scenario, "roll", rngFor(17, id, 0), low)
    const higherReserve = simulateArm(scenario, "roll", rngFor(17, id, 0), high)
    assert.ok(lowerReserve.copies >= higherReserve.copies)
    assert.ok(lowerReserve.gold <= higherReserve.gold && higherReserve.gold >= high.reserve)
  }
})
