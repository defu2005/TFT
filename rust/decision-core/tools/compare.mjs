import assert from "node:assert/strict"
import { execFileSync, spawnSync } from "node:child_process"
import path from "node:path"
import { fileURLToPath } from "node:url"
import {
  BASE, canonical, evaluateMcp, loadCases, loadManifest, loadOracle, ROOT,
} from "../../../test/harness/decision-parity/run.mjs"

const manifest = fileURLToPath(new URL("../Cargo.toml", import.meta.url))
const cargoArgs = ["--locked", "--manifest-path", manifest]
const enginePaths = [
  "package.json", "package-lock.json", "src/data/profile.js", "src/data/rules.js",
  "src/engine/decide.js", "src/engine/odds.js", "src/engine/reason.js", "src/mcp/tools.js",
]
const drift = execFileSync("git", ["diff", "--name-only", BASE, "--", ...enginePaths], {
  cwd: ROOT, encoding: "utf8",
})
assert.equal(drift, "", `Node dependencies differ from ${BASE}`)

execFileSync("cargo", ["build", ...cargoArgs], { stdio: "inherit" })
const metadata = JSON.parse(execFileSync("cargo", ["metadata", ...cargoArgs,
  "--no-deps", "--format-version", "1"], { encoding: "utf8" }))
const binary = path.join(metadata.target_directory, "debug",
  process.platform === "win32" ? "tft-decision-core.exe" : "tft-decision-core")

function evaluateRust(input) {
  const result = spawnSync(binary, [], { input: JSON.stringify(input), encoding: "utf8" })
  assert.ifError(result.error)
  assert.equal(result.status, 0, result.stderr)
  return JSON.parse(result.stdout)
}

function projectNode(body) {
  const candidates = body.candidates.filter(candidate => candidate.action === "buy")
  let decision
  if (body.action === "buy") {
    const match = /^Mua ô ([1-5]) \(/u.exec(body.text)
    assert.ok(match, `missing chosen buy slot in MCP reason: ${body.text}`)
    const slot = Number(match[1]) - 1
    const chosen = candidates.find(candidate => candidate.slot === slot)
    assert.ok(chosen)
    decision = { action: "buy", slot, score: chosen.score, hit: chosen.hit }
  } else if (body.action === "hold") {
    decision = { action: "hold" }
  } else {
    assert.ok(["xp", "roll", "sell"].includes(body.action), body.action)
    decision = { action: "unsupported", reason: body.action }
  }
  return { decision, factors: body.factors, candidates }
}

const oracle = loadOracle()
assert.equal(oracle.generatedFrom, BASE)
const minimalIds = new Set(loadManifest().minimal.map(({ id }) => id))
assert.equal(minimalIds.size, 5)
const cases = loadCases()
assert.deepEqual(cases.map(({ id }) => id).sort(), Object.keys(oracle.cases).sort())
for (const { id, input } of cases) {
  const frozen = oracle.cases[id].mcp
  assert.equal(canonical(await evaluateMcp(input)), canonical(frozen), `live Node vs frozen: ${id}`)
  const expected = projectNode(frozen)
  assert.equal(canonical(evaluateRust(input)), canonical(expected), `Rust vs frozen MCP projection: ${id}`)
  console.log(`#43 ${id}: ${expected.decision.reason ?? expected.decision.action}`)
}

const unit = { id: "SyntheticBuy", cost: 3, priority: 2 }
const state = { level: 7, gold: 2, hp: 80, stage: 4 }
const shop = (offer) => [offer, null, null, null, null]
const target = { id: "Another", cost: 3, copiesLeft: 18, champsAtCost: 1, priority: 5 }
const extra = [
  ["displayed-price-fits", { ...state, shop: shop({ ...unit, price: 2 }) }, "buy"],
  ["tier-price-too-high", { ...state, shop: shop(unit) }, "hold"],
  ["displayed-price-too-high", { ...state, gold: 3, shop: shop({ ...unit, price: 4 }) }, "hold"],
  ["free-displayed-price", { ...state, gold: 0, shop: shop({ ...unit, price: 0 }) }, "buy"],
  ["gold-flag-overrides-number", { ...state, gold: 30, hudGoldUnknown: true, shop: shop(unit) }, "hold"],
  ["level-flag-overrides-number", { ...state, gold: 30, hudLevelUnknown: true, shop: shop(unit) }, "buy"],
  ["nonpositive-score-after-interest-loss", {
    ...state, gold: 10, shop: shop({ ...unit, priority: 0.1 }),
  }, "hold"],
  ["buy-before-roll", { ...state, gold: 20, shop: shop(unit), target }, "buy"],
  ["roll-uses-remaining-budget", { ...state, gold: 12, shop: shop(unit), target }, "roll"],
  ["xp-outscores-buy", { ...state, level: 4, gold: 50, shop: shop(unit) }, "xp"],
  ["bench-sell-outside-slice", {
    ...state, gold: 20, bench: [{ id: "Filler", sellValue: 1 }], shop: shop(unit),
  }, "sell"],
  ["full-bench-allows-upgrade", {
    ...state, gold: 20, bench: [{ id: unit.id }, { id: unit.id }], shop: shop(unit),
  }, "buy"],
  ["target-priority-and-pool", {
    ...state, gold: 20, shop: shop({ ...unit, priority: 0, poolCopies: 0 }),
    target: { ...target, id: unit.id },
  }, "buy"],
  ["unknown-metadata-is-stripped", {
    ...state, gold: 20, extra: true, shop: shop({ ...unit, extra: true }),
  }, "buy"],
]
for (const [id, input, action] of extra) {
  const node = await evaluateMcp(input)
  assert.equal(node.action, action, id)
  assert.equal(canonical(evaluateRust(input)), canonical(projectNode(node)), `Rust vs live MCP: ${id}`)
  console.log(`extra ${id}: ${action}`)
}
console.log(`${cases.length} frozen MCP cases (including all ${minimalIds.size} minimal), ${extra.length} extra live MCP cases`)
