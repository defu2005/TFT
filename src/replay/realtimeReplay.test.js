import assert from "node:assert/strict"
import fs from "node:fs"
import test from "node:test"
import { createHudXpDecider, replayRealtime } from "./realtimeReplay.js"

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

async function collect(input, options = {}, replayConfig = config) {
  const output = []
  await replayRealtime(input, replayConfig, entry => output.push(entry), { speed: 0, ...options })
  return output
}

test("real Set 19 XP purchases invalidate the active suggestion before evaluating the new snapshot", async () => {
  const load = name => JSON.parse(fs.readFileSync(new URL(`../data/fixtures/set19-live-xp/${name}.json`, import.meta.url)))
  const output = await collect(load("input"), {}, load("config"))
  const suggestions = output.flatMap((entry, index) => entry.type === "suggestion" ? [index] : [])
  assert.deepEqual(suggestions.map(index => output[index].xpRemaining), [42, 38, 34, 30, 26])
  assert.deepEqual(suggestions.map(index => output[index + 1].at.frame), [337, 348, 359, 373, 447])
  for (const index of suggestions) {
    const buy = output[index]
    const next = output[index + 1]
    assert.equal(buy.action, "xp")
    assert.equal(buy.goldCost, 4)
    assert.equal(next.type, "invalidate")
    assert.equal(next.reason, "buy_xp")
    assert.ok(next.mediaTimeMs < buy.validUntilMediaMs)
  }
  assert.equal(output.filter(entry => entry.type === "invalidate" && entry.reason === "buy_xp").length, 11)
  assert.deepEqual(output.filter(entry => entry.type === "abstain").map(entry => entry.at.frame), [447, 522, 526])
})

test("leveling budget suggests the last XP purchase on the real VOD with 20 gold reserved", async () => {
  const load = name => JSON.parse(fs.readFileSync(new URL(`../data/fixtures/set19-live-xp/${name}.json`, import.meta.url)))
  const output = await collect(load("input"), {}, { ...load("config"), levelUpReserveGold: 20 })
  const xp = output.filter(entry => entry.action === "xp")
  assert.deepEqual(xp.map(entry => entry.at.frame), [330, 337, 348, 359, 443, 447, 522])
  assert.deepEqual(xp.map(entry => entry.goldAfterLevel), Array(7).fill(23))
  assert.deepEqual(xp.map(entry => entry.goldToNextLevel), [44, 40, 36, 32, 28, 24, 4])
  for (const [snapshot, purchase] of [[447, 459], [522, 523]]) {
    const index = output.findIndex(entry => entry.at.frame === snapshot && entry.action === "xp")
    assert.equal(output[index + 1].at.frame, purchase)
    assert.equal(output[index + 1].reason, "buy_xp")
    assert.ok(output[index + 1].mediaTimeMs < output[index].validUntilMediaMs)
  }
  assert.equal(xp.at(-1).goldCost, 4)
  assert.equal(output.at(-1).type, "abstain")
})

test("leveling budget rounds the XP gap up and keeps the entire reserve", async () => {
  const input = recording()
  const snapshot = input.snapshots[0]
  snapshot.stage = observed(4)
  snapshot.self.level = observed(7)
  snapshot.self.xp = observed({ current: 55, needed: 60 })
  snapshot.self.shop = Array.from({ length: 5 }, () => observed({ kind: "empty" }))
  const replayConfig = { ...config, levelUpReserveGold: 20 }
  snapshot.self.gold = observed(27)
  assert.equal((await collect(input, {}, replayConfig))[0].type, "abstain")
  snapshot.self.gold = observed(28)
  const [xp] = await collect(input, {}, replayConfig)
  assert.equal(xp.action, "xp")
  assert.equal(xp.goldToNextLevel, 8)
  assert.equal(xp.goldAfterLevel, 20)
  assert.equal(xp.xpPurchasesToLevel, 2)

  snapshot.self.gold = observed(80)
  snapshot.self.xp = { status: "obscured", value: null, evidence_ids: [], reason: "covered" }
  assert.equal((await collect(input, {}, replayConfig))[0].type, "abstain")
})

test("HUD XP pilot reports one purchase and the full next-level budget", () => {
  const replayConfig = JSON.parse(fs.readFileSync(new URL("../data/fixtures/set19-live-xp/hud-config.json", import.meta.url)))
  const decide = createHudXpDecider(replayConfig, { now: () => 1000 })
  const hud = { set: 19, patch: "19.1", hudDetected: true, frame: 10, pts: 1000, mediaTimeMs: 0,
    scheduledAtMs: 1000, gold: 28, hp: 80, level: 7, stage: 4, round: 1,
    xp: { current: 52, needed: 60 }, shopSlots: Array(5).fill(null) }
  const suggestion = decide(hud)
  assert.equal(suggestion.action, "xp")
  assert.equal(suggestion.goldCost, 4)
  assert.equal(suggestion.xpRemaining, 8)
  assert.equal(suggestion.xpPurchasesToLevel, 2)
  assert.equal(suggestion.goldToNextLevel, 8)
  assert.equal(suggestion.goldAfterLevel, 20)
  assert.equal(suggestion.levelUpReserveGold, 20)
  assert.equal(suggestion.validUntilMediaMs, 250)
})

test("HUD XP pilot explains missing, inconsistent, stale and underfunded observations", () => {
  const replayConfig = JSON.parse(fs.readFileSync(new URL("../data/fixtures/set19-live-xp/hud-config.json", import.meta.url)))
  const decide = createHudXpDecider(replayConfig, { now: () => 1000, maxAgeMs: 250 })
  const hud = { set: 19, patch: "19.1", hudDetected: true, frame: 10, pts: 1000, mediaTimeMs: 0,
    scheduledAtMs: 1000, gold: 28, hp: 80, level: 7, stage: 4, round: 1,
    xp: { current: 52, needed: 60 }, shopSlots: Array(5).fill(null) }
  assert.equal(decide({ ...hud, xp: null }).reason, "xp_unobserved")
  assert.equal(decide({ ...hud, xp: { current: 60, needed: 60 } }).reason, "xp_inconsistent")
  assert.equal(decide({ ...hud, xp: { current: 61, needed: 60 } }).reason, "xp_inconsistent")
  assert.equal(decide({ ...hud, xp: { current: 52, needed: 56 } }).reason, "xp_threshold_mismatch")
  assert.equal(decide({ ...hud, level: 8, xp: { current: 0, needed: 60 } }).reason, "xp_threshold_mismatch")
  assert.equal(decide({ ...hud, gold: 27 }).reason, "insufficient_level_budget")
  assert.equal(decide({ ...hud, gold: 3 }).reason, "insufficient_gold_for_one_purchase")
  assert.equal(decide({ ...hud, scheduledAtMs: 700 }).reason, "state_expired_before_emit")
})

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

test("an unreadable HP observation stays unknown through replay", async () => {
  const input = recording()
  input.snapshots[0].self.hp = { status: "obscured", value: null, evidence_ids: [], reason: "covered" }
  const [result] = await collect(input)
  assert.equal(result.type, "abstain")
  assert.equal(result.reason, "economy_unobserved")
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

test("a real-roll snapshot requires a fresh price and can suggest a verified free refresh", async () => {
  const input = recording()
  input.data_kind = "vod"
  const snapshot = input.snapshots[0]
  snapshot.self.shop = Array.from({ length: 5 }, () => observed({ kind: "empty" }))
  snapshot.self.gold = observed(2)
  const replayConfig = { ...config, dataKind: "vod", rollContext: {
    [snapshot.id]: { id: "carry", cost: 1, copiesLeft: 28, champsAtCost: 2, mode: "ordinary" },
  } }
  assert.equal((await collect(input, {}, replayConfig))[0].type, "abstain")
  snapshot.self.reroll_price = observed(0, "frame-61")
  assert.equal((await collect(input, {}, replayConfig))[0].type, "abstain")
  snapshot.self.reroll_price = observed(1)
  assert.equal((await collect(input, {}, replayConfig))[0].type, "abstain")
  snapshot.self.reroll_price = observed(0)
  const [roll] = await collect(input, {}, replayConfig)
  assert.equal(roll.action, "roll")
  assert.equal(roll.goldCost, 0)
  assert.equal(roll.goldFloor, 0)
  snapshot.self.reroll_price = observed(2)
  snapshot.self.gold = observed(32)
  assert.equal((await collect(input, {}, replayConfig))[0].goldCost, 2)
})

test("the bench-space roll scenario still requires space and a complete shop", async () => {
  const input = recording()
  const snapshot = input.snapshots[0]
  const unknown = { status: "untested", value: null, evidence_ids: [], reason: "roster not read" }
  snapshot.self.board = unknown
  snapshot.self.shop = Array.from({ length: 5 }, () => observed({ kind: "empty" }))
  const candidate = { id: "carry", cost: 1, copiesLeft: 28, champsAtCost: 2, mode: "ordinary" }
  const rollContext = { [snapshot.id]: candidate }
  const replayConfig = { ...config, rollContext }
  assert.equal((await collect(input, {}, replayConfig))[0].type, "abstain")

  candidate.rosterMode = "bench_space_only"
  const [roll] = await collect(input, {}, replayConfig)
  assert.equal(roll.action, "roll")
  assert.equal(roll.assumptions.rosterMode, "bench_space_only")
  snapshot.self.shop[2] = unknown
  assert.equal((await collect(input, {}, replayConfig))[0].type, "abstain")
  snapshot.self.shop[2] = observed({ kind: "empty" })
  snapshot.self.bench.value.units = Array.from({ length: 9 }, (_, slot) => unreadableUnit(1, slot))
  assert.equal((await collect(input, {}, replayConfig))[0].type, "abstain")
})

test("buys the observed slot only when gold covers its price", async () => {
  const input = recording()
  const { self } = input.snapshots[0]
  self.shop = [...self.shop.slice(1), self.shop[0]]
  self.gold = observed(2)
  const [buy] = await collect(input)
  assert.equal(buy.action, "buy")
  assert.equal(buy.slot, 5)
  self.gold = observed(1)
  const [hold] = await collect(input)
  assert.equal(hold.type, "abstain")
})

test("a full bench allows a purchase that completes an upgrade", async () => {
  const input = recording()
  const { self } = input.snapshots[0]
  const units = Array.from({ length: 9 }, (_, slot) => ({
    track_id: `unit-${slot}`, kind: observed("champion"), stars: observed(1),
    identity: observed({ id: `other-${slot}` }), position: observed({ zone: "bench", slot }),
  }))
  self.bench.value.units = units
  const [hold] = await collect(input)
  assert.equal(hold.type, "abstain")
  units[0].identity = observed({ id: "carry" })
  units[1].identity = observed({ id: "carry" })
  const [buy] = await collect(input)
  assert.equal(buy.action, "buy")
  assert.equal(buy.unitId, "carry")
})

const unreadableUnit = (stars, slot = 0) => ({
  track_id: `bench-${slot}`, kind: observed("champion"), stars: observed(stars),
  identity: { status: "ambiguous", value: null, evidence_ids: [], reason: "unclear model" },
  position: observed({ zone: "bench", slot }),
})

test("buys with an unreadable identity when the bench has space and nine copies are impossible", async () => {
  const input = recording()
  input.snapshots[0].self.bench.value.units = [unreadableUnit(2)]
  const [buy] = await collect(input)
  assert.equal(buy.action, "buy")
  assert.equal(buy.slot, 1)
  assert.equal(buy.goldCost, 2)
})

test("abstains when unreadable identities could already represent nine copies", async () => {
  const input = recording()
  input.snapshots[0].self.bench.value.units = [unreadableUnit(3)]
  const [hold] = await collect(input)
  assert.equal(hold.reason, "shop_target_unclear")
})

test("an unreadable identity on a full bench cannot establish room for a buy", async () => {
  const input = recording()
  input.snapshots[0].self.bench.value.units = Array.from({ length: 9 }, (_, slot) => ({
    ...unreadableUnit(1, slot),
    ...(slot < 8 ? { identity: observed({ id: slot < 2 ? "carry" : `other-${slot}` }) } : {}),
  }))
  const [hold] = await collect(input)
  assert.equal(hold.reason, "shop_target_unclear")
})

test("a reroll clears the buy and an old shop reading cannot reissue it", async () => {
  const input = recording()
  const next = structuredClone(input.snapshots[0])
  const nextFrame = input.evidence[1]
  next.id = "snapshot-61"
  next.at = nextFrame.at
  for (const field of [next.view, next.phase, next.stage, next.self.gold, next.self.level, next.self.hp]) {
    field.evidence_ids = [nextFrame.id]
  }
  input.snapshots.push(next)
  input.events[0].type = "reroll"
  const output = await collect(input)
  assert.deepEqual(output.map(event => event.type), ["suggestion", "invalidate", "abstain"])
  assert.equal(output[1].reason, "reroll")
})

test("an unreadable offer blocks a roll even when its champion is outside the line", async () => {
  const input = recording()
  const snapshot = input.snapshots[0]
  const offer = snapshot.self.shop[0].value
  offer.identity = observed({ id: "other" })
  snapshot.self.shop = [observed(offer), ...Array.from({ length: 4 }, () => observed({ kind: "empty" }))]
  const replayConfig = { ...config, rollContext: {
    [snapshot.id]: { id: "carry", cost: 1, copiesLeft: 28, champsAtCost: 2, mode: "ordinary" },
  } }
  const [roll] = await collect(input, {}, replayConfig)
  assert.equal(roll.action, "roll")

  offer.price = { status: "obscured", value: null, evidence_ids: [], reason: "covered" }
  const [hold] = await collect(input, {}, replayConfig)
  assert.equal(hold.type, "abstain")
})

test("rejects the old level 7 XP threshold even when the engine wants to level", async () => {
  const input = recording()
  const snapshot = input.snapshots[0]
  snapshot.stage = observed(4)
  snapshot.self.level = observed(7)
  snapshot.self.gold = observed(54)
  snapshot.self.xp = observed({ current: 52, needed: 56 })
  snapshot.self.shop = Array.from({ length: 5 }, () => observed({ kind: "empty" }))
  const [hold] = await collect(input)
  assert.equal(hold.type, "abstain")
  assert.equal(hold.reason, "xp_threshold_mismatch")
})

test("rejects a stale previous-level threshold after the observed level changes", async () => {
  const input = recording()
  const snapshot = input.snapshots[0]
  snapshot.stage = observed(6)
  snapshot.self.level = observed(8)
  snapshot.self.gold = observed(80)
  snapshot.self.xp = observed({ current: 2, needed: 60 })
  snapshot.self.shop = Array.from({ length: 5 }, () => observed({ kind: "empty" }))
  const replayConfig = { ...config, xpThresholdsByLevel: { 7: 60, 8: 68 } }
  const [hold] = await collect(input, {}, replayConfig)
  assert.equal(hold.type, "abstain")
  assert.equal(hold.reason, "xp_threshold_mismatch")
})
