import assert from "node:assert/strict"
import fs from "node:fs"
import test from "node:test"
import { evaluateReplay } from "./evaluate.js"

function load(name, configName = name) {
  const json = (folder, file) => JSON.parse(fs.readFileSync(new URL(`../data/fixtures/${folder}/${file}.json`, import.meta.url)))
  return { input: json(name, "input"), config: json(configName, "config") }
}

test("counts active purchase matches on the real XP fixture and separates uncovered labels", async () => {
  const { input, config } = load("set19-live-xp")
  const result = await evaluateReplay(input, { ...config, levelUpReserveGold: 20 })
  assert.equal(result.suggestions.xp, 7)
  assert.equal(result.transactions.length, 11)
  assert.deepEqual(result.transactions.map(row => row.outcome), [
    "matched", "matched", "matched", "matched", "matched", "matched",
    "no_active_suggestion", "no_active_suggestion", "no_active_suggestion", "no_active_suggestion", "matched",
  ])
  assert.deepEqual(result.transactions.at(-1), {
    eventId: "buy-xp-523", frame: 523, type: "buy_xp", outcome: "matched", suggestionFrame: 522,
  })
})

test("a real purchase after the tooltip cancellation has no active suggestion", async () => {
  const { input, config } = load("set19-live-varus")
  const result = await evaluateReplay(input, config)
  assert.equal(result.suggestions.buy, 1)
  assert.equal(result.invalidations.ui_change, 1)
  assert.equal(result.transactions[0].outcome, "no_active_suggestion")
  assert.equal(result.transactions[0].suggestionFrame, null)
})

test("a paid refresh without verified pool context is recorded without an active roll suggestion", async () => {
  const { input, config } = load("set19-live-roll", "set19-live-xp")
  const result = await evaluateReplay(input, config)
  assert.equal(result.suggestions.roll, undefined)
  assert.deepEqual(result.transactions, [{
    eventId: "reroll-308", frame: 308, type: "reroll", outcome: "no_active_suggestion", suggestionFrame: null,
  }])
})

test("the paid-roll scenario matches a refresh after the pre-roll VOD snapshot", async () => {
  const { input, config } = load("set19-live-roll")
  const result = await evaluateReplay(input, config)
  assert.equal(result.suggestions.roll, 1)
  assert.deepEqual(result.transactions, [{
    eventId: "reroll-308", frame: 308, type: "reroll", outcome: "matched", suggestionFrame: 300,
  }])
})

test("a second match distinguishes an expired XP suggestion from the replacement and a free roll", async () => {
  const { input, config } = load("set19-live-game2", "set19-live-xp")
  const baseline = await evaluateReplay(input, config)
  const budget = await evaluateReplay(input, { ...config, levelUpReserveGold: 20 })
  assert.equal(baseline.transactions.filter(row => row.outcome === "matched").length, 4)
  assert.equal(budget.transactions.filter(row => row.outcome === "matched").length, 7)
  assert.equal(budget.suggestions.xp, 8)
  assert.equal(budget.invalidations.state_expired, 1)
  assert.equal(budget.transactions.find(row => row.frame === 600).suggestionFrame, 599)
  assert.deepEqual(budget.transactions.at(-1), {
    eventId: "game2-free-roll-666", frame: 666, type: "reroll", outcome: "no_active_suggestion", suggestionFrame: null,
  })
})

test("a typed transaction records conflicting or unreadable evidence separately", async () => {
  const { input, config } = load("set19-live-xp")
  const [first, second, third] = input.events
  first.details.price.value = 6
  second.details = {}
  third.type = "reroll"
  const result = await evaluateReplay(input, config)
  assert.deepEqual(result.transactions.slice(0, 3).map(row => row.outcome), [
    "unverified_details", "unverified_details", "different_action",
  ])
  delete first.details.gold_before
  delete first.details.gold_after
  const differentPrice = await evaluateReplay(input, config)
  assert.equal(differentPrice.transactions[0].outcome, "different_price")
})
