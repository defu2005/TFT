import assert from "node:assert/strict"
import fs from "node:fs"
import test from "node:test"
import { replayRealtime } from "./realtimeReplay.js"

const baseline = JSON.parse(fs.readFileSync(new URL("../data/fixtures/vod-input-v1.example.json", import.meta.url)))
const observed = (value, id = "frame-60") => ({ status: "observed", value, evidence_ids: [id], reason: null })
const config = {
  set: "19", patch: "19.1", dataKind: "synthetic", priorities: { carry: 5 },
  profile: { set: "19", base: {
    maxCost: 5, poolCopies: [0, 30, 25, 18, 10, 9], champsPerCost: [0, 13, 13, 13, 12, 8],
    shopOdds: [null, ...Array.from({ length: 11 }, () => [0.2, 0.4, 0.2, 0.15, 0.05])],
  }, patches: [{ version: "19.1" }] },
}
function recording() {
  const input = structuredClone(baseline)
  input.match.set = observed("19")
  input.match.patch = observed("19.1")
  const state = input.snapshots[0]
  state.self.board = observed({ owner_id: observed("self"), units: [], enumeration: "complete" })
  state.self.bench = structuredClone(state.self.board)
  state.self.shop[0].value.identity = observed({ id: "carry", display_name: "Carry" })
  state.self.shop[0].value.cost_tier = observed(1)
  return input
}

async function collect(input, options = {}) {
  const output = []
  await replayRealtime(input, config, entry => output.push(entry), { speed: 0, ...options })
  return output
}

test("uses the visible price, and invalidates a buy when the recorded action appears", async () => {
  const output = await collect(recording())
  assert.equal(output[0].type, "suggestion")
  assert.equal(output[0].action, "buy")
  assert.equal(output[0].slot, 1)
  assert.equal(output[0].goldCost, 2)
  assert.equal(output[1].type, "invalidate")
  assert.equal(output[1].at.frame, 61)
})

test("abstains when an intended purchase has no observed price", async () => {
  const input = recording()
  input.snapshots[0].self.shop[0].value.price = { status: "obscured", value: null, evidence_ids: [], reason: "covered" }
  const output = await collect(input)
  assert.equal(output[0].type, "abstain")
  assert.equal(output[0].reason, "shop_target_unclear")
})

test("an observation tied to a later frame cannot drive an earlier recommendation", async () => {
  const input = recording()
  input.snapshots[0].self.gold.evidence_ids = ["frame-61"]
  const output = await collect(input)
  assert.equal(output[0].type, "abstain")
  assert.equal(output[0].reason, "economy_unobserved")
})

test("pacing derives elapsed milliseconds from original PTS and a fixed clock", async () => {
  const waits = []
  let clock = 50
  const output = await collect(recording(), {
    speed: 1, now: () => clock, sleep: async ms => { waits.push(ms); clock += ms },
  })
  assert.equal(output[0].at.frame, 60)
  assert.equal(waits.length, 2)
  assert.equal(waits[0], 1000)
  assert.ok(Math.abs(waits[1] - 1000 / 60) < 1e-8)
})

test("recommends one XP purchase and keeps the observed Set 19 XP threshold", async () => {
  const input = recording()
  const state = input.snapshots[0]
  state.stage = observed(4)
  state.self.level = observed(7)
  state.self.gold = observed(54)
  state.self.xp = observed({ current: 52, needed: 60 })
  state.self.shop = Array.from({ length: 5 }, () => observed({ kind: "empty" }))
  const [suggestion] = await collect(input)
  assert.equal(suggestion.action, "xp")
  assert.equal(suggestion.goldCost, 4)
  assert.equal(suggestion.xpRemaining, 8)
})

test("roll with a frame-local ordinary shop assumption only suggests one refresh", async () => {
  const input = recording()
  const s = input.snapshots[0]
  s.self.shop = Array.from({ length: 5 }, () => observed({ kind: "empty" }))
  const output = []
  await replayRealtime(input, { ...config, rollContext: {
    [s.id]: { id: "carry", cost: 1, copiesLeft: 28, champsAtCost: 2, mode: "ordinary" },
  } }, entry => output.push(entry), { speed: 0 })
  assert.equal(output[0].action, "roll")
  assert.equal(output[0].goldCost, 2)
  assert.equal(output[0].goldFloor, 10)
})
