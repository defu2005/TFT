import assert from "node:assert/strict"
import test from "node:test"
import { BASE, PIN_PATHS, check, loadOracle, lockedSchemaKeys, mcpInputSchema } from "./run.mjs"

test("decision parity oracle matches the Node CLI and MCP entry points", { timeout: 20_000 }, async () => {
  const report = await check()
  assert.equal(report.ok, true, report.summary)
})

test("a changed fixture fails the oracle check", { timeout: 20_000 }, async () => {
  const report = await check({
    transformInput(item) {
      if (item.id !== "replay-synthetic#1") return item
      return { ...item, input: { ...item.input, gold: 1 } }
    },
  })
  assert.equal(report.ok, false)
  assert.ok(report.failures.some((failure) => failure.id === "replay-synthetic#1"))
})

test("a changed expected output fails the oracle check", { timeout: 20_000 }, async () => {
  const report = await check({
    transformExpected(oracle) {
      const next = structuredClone(oracle)
      next.cases.sufficient.mcp.action = "hold"
      return next
    },
  })
  assert.equal(report.ok, false)
  assert.ok(report.failures.some((failure) => failure.id === "sufficient" && failure.interface === "mcp"))
})

test("minimal cases keep sufficient, unknown, decline, and tie contracts", () => {
  const oracle = loadOracle()
  assert.equal(oracle.generatedFrom, BASE)
  assert.deepEqual(oracle.volatileRecordKeys, ["ts", "latencyMs"])

  const sufficient = oracle.cases.sufficient
  assert.equal(sufficient.mcp.action, "buy")
  assert.equal(sufficient.cli.record.decision.action, "buy")
  assert.equal(sufficient.cli.record.decision.slot, 1)
  assert.equal(sufficient.cli.record.schema, 2)
  assert.equal(sufficient.cli.record.sourceKind, "replay")
  assert.equal("ts" in sufficient.cli.record, false)
  assert.equal("latencyMs" in sufficient.cli.record, false)

  const optional = oracle.cases["optional-unknown"]
  assert.equal(optional.mcp.action, "buy")
  assert.equal(optional.mcp.factors.level, null)
  assert.equal(optional.mcp.factors.shopKnown, false)
  assert.equal(optional.mcp.candidates.find((candidate) => candidate.slot === 0).hit, null)
  assert.equal(optional.mcp.candidates.find((candidate) => candidate.slot === 1).unknown, true)
  assert.equal(optional.mcp.candidates.find((candidate) => candidate.slot === 2).note, "chưa đọc được giá mua")
  assert.equal(optional.cli.record.decision.hit, null)

  assert.equal(oracle.cases["missing-gold-declines"].mcp.action, "hold")
  assert.equal(oracle.cases["missing-gold-declines"].cli.record.decision.action, "hold")
  assert.equal(oracle.cases["stale-hud-rejection-shape"].mcp.action, "hold")
  assert.equal(oracle.cases["stale-hud-rejection-shape"].cli.record.decision.action, "hold")
  assert.equal(oracle.cases["stale-hud-rejection-shape"].mcp.factors.gold, null)
  assert.equal(oracle.cases["stale-hud-rejection-shape"].mcp.factors.level, null)
})

test("tie scores keep the earlier shop slot and the trace order", () => {
  const tie = loadOracle().cases["tie-slot-order"]
  const twins = tie.mcp.candidates.filter((candidate) => candidate.action === "buy" && candidate.unit === "Twin")
  assert.deepEqual(twins.map((candidate) => candidate.slot), [0, 1])
  assert.equal(twins[0].score, twins[1].score)
  assert.equal(tie.mcp.action, "buy")
  assert.equal(tie.cli.record.decision.slot, 0)
  assert.match(tie.mcp.text, /^Mua ô 1 /)
  assert.deepEqual(
    tie.mcp.candidates.map((candidate) => (candidate.action === "buy" ? `buy:${candidate.slot}` : candidate.action)),
    ["buy:0", "buy:1", "buy:2", "buy:3", "buy:4", "xp", "roll", "sell"],
  )
  assert.equal(tie.mcp.candidates.at(-1).note, "không có dữ liệu bench")
})

test("MCP schema keys stay the master tft_evaluate_state contract", () => {
  const keys = lockedSchemaKeys()
  assert.deepEqual(keys.state, [
    "bench",
    "board",
    "freeRolls",
    "gold",
    "hp",
    "hudGoldUnknown",
    "hudLevelUnknown",
    "level",
    "shop",
    "shopUnknownSlots",
    "stage",
    "target",
  ])
  assert.deepEqual(keys.shopUnit, ["champsAtCost", "copiesOwned", "cost", "id", "poolCopies", "price", "priority", "takenByOthers"])
  assert.deepEqual(keys.target, ["champsAtCost", "copiesLeft", "cost", "id", "priority"])
  assert.deepEqual(keys.owned, ["id", "priority", "sellValue", "star"])
  assert.deepEqual(keys.bench, keys.owned)
  assert.equal(Object.hasOwn(mcpInputSchema().shape, "xpGoldRequired"), false)
})

test("historical pin is an exact dependency list, not the engine tree", () => {
  assert.deepEqual([...PIN_PATHS], [
    "package-lock.json",
    "package.json",
    "src/app.js",
    "src/core/coach.js",
    "src/data/profile.js",
    "src/data/rules.js",
    "src/engine/decide.js",
    "src/engine/odds.js",
    "src/engine/reason.js",
    "src/ingest/sources.js",
    "src/log/decisionLog.js",
    "src/main.js",
    "src/mcp/tools.js",
  ])
})

test("the registered MCP schema rejects a shop that is not five slots", () => {
  const schema = mcpInputSchema()
  assert.throws(() => schema.parse({ level: 7, gold: 10, hp: 80, stage: 3, shop: [] }))
  const parsed = schema.parse({ level: null, gold: null, hp: 80, stage: 3, shop: null })
  assert.equal(parsed.level, null)
  assert.equal(parsed.gold, null)
  assert.equal(parsed.shop, null)
})
