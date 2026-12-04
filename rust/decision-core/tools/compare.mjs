import assert from "node:assert/strict"
import { execFileSync, spawnSync } from "node:child_process"
import fs from "node:fs/promises"
import os from "node:os"
import path from "node:path"
import { fileURLToPath, pathToFileURL } from "node:url"
import { parseArgs } from "node:util"

const sourcePin = "013450a6d57ad766401660e6999fa92f99cceb42"
const root = fileURLToPath(new URL("../../../", import.meta.url))
const manifest = fileURLToPath(new URL("../Cargo.toml", import.meta.url))
const harnessPath = "test/harness/decision-parity"
const harnessFiles = ["run.mjs", "cases/manifest.json", "expected/oracle.json"]
const enginePaths = [
  "package.json", "package-lock.json", "src/data/profile.js", "src/data/rules.js",
  "src/engine/decide.js", "src/engine/odds.js", "src/engine/reason.js", "src/mcp/tools.js",
  "src/data/fixtures/replay-synthetic.json",
]

function git(checkout, args) {
  return spawnSync("git", ["--no-replace-objects", ...args], {
    cwd: checkout, encoding: "utf8", env: { ...process.env, GIT_NO_LAZY_FETCH: "1" },
  })
}

function gitError(result) {
  return result.error?.message ?? (result.stderr?.trim() || result.signal)
}

function verifySource(checkout, requirePinnedHead) {
  const pin = git(checkout, ["cat-file", "-e", `${sourcePin}^{commit}`])
  if (pin.status !== 0) {
    throw new Error(`Cannot verify Node source pin ${sourcePin} in ${checkout}: ${gitError(pin)}`)
  }
  if (requirePinnedHead) {
    const prefix = git(checkout, ["rev-parse", "--show-prefix"])
    if (prefix.status !== 0 || prefix.stdout.trim()) {
      throw new Error(`--node-checkout must point to the Git worktree root: ${checkout}`)
    }
    const head = git(checkout, ["rev-parse", "--verify", "HEAD"])
    if (head.status !== 0) {
      throw new Error(`Cannot determine Node checkout HEAD in ${checkout}: ${gitError(head)}`)
    }
    if (head.stdout.trim() !== sourcePin) {
      throw new Error(`Node checkout HEAD ${head.stdout.trim()} differs from required pin ${sourcePin}`)
    }
  }

  const drift = git(checkout, [
    "diff", "--no-ext-diff", "--name-only", "--exit-code", sourcePin, "--", ...enginePaths,
  ])
  if (drift.status === 1) {
    throw new Error(`Node dependencies differ from ${sourcePin}:\n${drift.stdout.trim()}`)
  }
  if (drift.status !== 0) {
    throw new Error(`Cannot verify Node source pin ${sourcePin} in ${checkout}: ${gitError(drift)}`)
  }
}

async function compareHistorical(checkout, trace) {
  const sandbox = await fs.mkdtemp(path.join(os.tmpdir(), "tft-decision-compare-"))
  try {
    // Read the engine, replay input and dependency lock from the same commit.
    const archive = path.join(sandbox, "source.tar")
    const archived = git(checkout, [
      "archive", "--format=tar", "--output", archive, sourcePin, "--", ...enginePaths,
    ])
    if (archived.status !== 0) {
      throw new Error(`Cannot materialize Node source pin ${sourcePin}: ${gitError(archived)}`)
    }
    execFileSync("tar", ["-xf", archive, "-C", sandbox], { stdio: "inherit" })
    // The harness postdates the engine pin. Keep its relative imports inside
    // the sandbox so evaluation and fixture loading both use historical files.
    for (const file of harnessFiles) {
      const relative = path.join(harnessPath, file)
      const destination = path.join(sandbox, relative)
      await fs.mkdir(path.dirname(destination), { recursive: true })
      await fs.copyFile(path.join(root, relative), destination)
    }
    try {
      execFileSync("npm", ["ci", "--offline", "--ignore-scripts", "--no-audit", "--no-fund"], {
        cwd: sandbox, stdio: ["ignore", "ignore", "pipe"],
      })
    } catch (error) {
      throw new Error(`Cannot install Node dependencies from lockfile at ${sourcePin}; populate the npm cache: ${error.message}`)
    }
    await compare(await import(pathToFileURL(path.join(sandbox, harnessPath, "run.mjs")).href), trace)
  } finally {
    await fs.rm(sandbox, { recursive: true, force: true })
  }
}

function buildRust() {
  const binName = "tft-decision-core"
  const build = execFileSync("cargo", [
    "build", "--locked", "--manifest-path", manifest, "--bin", binName,
    "--message-format=json-render-diagnostics",
  ], { cwd: root, encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] })
  // Use the artifact Cargo actually built, including any configured target triple.
  const artifact = build.trim().split("\n").map(line => JSON.parse(line)).find(message =>
    message.reason === "compiler-artifact" && message.target.name === binName
      && message.target.kind.includes("bin") && typeof message.executable === "string",
  )
  assert.ok(artifact, `Cargo did not report an executable for ${binName}`)
  return artifact.executable
}

function evaluateRust(binary, input, flag) {
  const result = spawnSync(binary, flag ? [flag] : [], { input: JSON.stringify(input), encoding: "utf8" })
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

const traceCases = [
  ["raw-roll-score-below-threshold", { ...state, gold: 20, target: { ...target, priority: 0.5 } }],
  ["unknown-gold-retains-roll-count", { ...state, gold: 20, hudGoldUnknown: true, target, freeRolls: 1 }],
  ["unknown-level-at-xp-target", { ...state, level: 8, hudLevelUnknown: true, gold: 55, target }],
  ["free-roll-without-gold", { ...state, gold: 0, target, freeRolls: 2 }],
  ["bench-order-and-in-line-reasons", {
    ...state, gold: 20, shop: shop(unit), target, bench: [
      { id: "NoValue" }, { id: target.id, sellValue: 4 }, { id: unit.id, sellValue: 3 },
      { id: "InLine", priority: 1, sellValue: 2 }, { id: "Filler", sellValue: 0 },
    ],
  }],
  ["bench-gap-with-unblocked-buy", {
    ...state, gold: 20, shop: shop(unit), bench: [null, { id: "Filler", sellValue: 1 }],
  }],
]

// The two inputs reproduce the explanation mismatches reported by #76.
const explanationCases = [
  ["double-rounding", {
    level: null, gold: 2, stage: 2, hp: 80,
    shop: shop({ id: "Tiny", cost: 1, priority: 0.0115 }),
  }],
  ["roll-threshold", {
    level: 7, gold: 14, stage: 4, hp: 80,
    shop: shop({ id: "Offer", cost: 3, price: 1, priority: 0.4 }),
    target: { id: "Target", cost: 3, copiesLeft: 18, champsAtCost: 1,
      priority: (0.4501 + 0.5) / (0.92224 * 0.8) },
  }],
]

async function compare({ BASE, canonical, evaluateMcp, loadCases, loadManifest, loadOracle }, trace) {
  assert.equal(BASE, sourcePin, "The oracle harness declares a different Node source pin")
  const oracle = loadOracle()
  assert.equal(oracle.generatedFrom, BASE)
  const minimalIds = new Set(loadManifest().minimal.map(({ id }) => id))
  assert.equal(minimalIds.size, 5)
  const cases = loadCases()
  assert.equal(cases.length, 11)
  assert.deepEqual(cases.map(({ id }) => id).sort(), Object.keys(oracle.cases).sort())
  const binary = buildRust()
  function compareTrace(id, input, node, projected) {
    if (!trace) return
    const actual = evaluateRust(binary, input, "--trace")
    const expected = { ...projected, candidates: node.candidates }
    assert.deepEqual(JSON.parse(canonical(actual)), JSON.parse(canonical(expected)), `Rust vs Node ordered full trace: ${id}`)
  }
  for (const { id, input } of cases) {
    const frozen = oracle.cases[id].mcp
    assert.equal(canonical(await evaluateMcp(input)), canonical(frozen), `live Node vs frozen: ${id}`)
    const expected = projectNode(frozen)
    assert.equal(canonical(evaluateRust(binary, input)), canonical(expected), `Rust vs frozen MCP projection: ${id}`)
    compareTrace(id, input, frozen, expected)
    console.log(`#43 ${id}: ${expected.decision.reason ?? expected.decision.action}`)
  }

  for (const [id, input, action] of extra) {
    const node = await evaluateMcp(input)
    assert.equal(node.action, action, id)
    const expected = projectNode(node)
    assert.equal(canonical(evaluateRust(binary, input)), canonical(expected), `Rust vs live MCP: ${id}`)
    compareTrace(id, input, node, expected)
    console.log(`extra ${id}: ${action}`)
  }
  console.log(`${cases.length} frozen MCP cases (including all ${minimalIds.size} minimal), ${extra.length} extra live MCP cases`)
  if (trace) {
    for (const [id, input] of traceCases) {
      const node = await evaluateMcp(input)
      compareTrace(id, input, node, projectNode(node))
      console.log(`trace ${id}: ${node.action}`)
    }
    console.log(`${cases.length + extra.length + traceCases.length} ordered full trace cases`)
    for (const [id, input] of explanationCases) {
      const node = await evaluateMcp(input)
      const projected = projectNode(node)
      assert.equal(projected.decision.action, "buy", id)
      assert.equal(canonical(evaluateRust(binary, input)), canonical(projected), id)
      compareTrace(id, input, node, projected)
      const { explanation, ...report } = evaluateRust(binary, input, "--explain-data")
      assert.deepEqual(report, evaluateRust(binary, input, "--trace"), id)
      const { buyScore, rollScore } = explanation
      const displayed = /điểm (\d+\.\d{2}),/u.exec(node.text)?.[1]
      assert.equal(buyScore.toFixed(2), displayed, id)
      assert.equal(rollScore > 0.45 && rollScore > buyScore, node.text.includes("Mua trước rồi mới roll"), id)
      if (id === "double-rounding") {
        assert.ok(Math.abs(buyScore - 0.0046) < 1e-12)
        assert.equal(report.decision.score, 0.005)
        assert.equal(displayed, "0.00")
      } else {
        assert.ok(Math.abs(rollScore - 0.4501) < 1e-12)
        assert.equal(report.candidates.find(candidate => candidate.action === "roll").score, 0.45)
        assert.ok(rollScore > buyScore)
      }
      console.log(`explanation ${id}: matches pinned Node`)
    }
  }
}

async function main() {
  const { values } = parseArgs({
    options: { "node-checkout": { type: "string" }, trace: { type: "boolean" }, help: { type: "boolean" } },
  })
  if (values.help) {
    console.log("Usage: node rust/decision-core/tools/compare.mjs [--node-checkout <pinned worktree>] [--trace]")
    return
  }
  const historical = values["node-checkout"]
  if (historical !== undefined) {
    assert.ok(historical, "--node-checkout requires a checkout path")
    const checkout = path.resolve(historical)
    verifySource(checkout, true)
    console.log(`Node oracle checkout: ${sourcePin}`)
    await compareHistorical(checkout, values.trace)
  } else {
    // Verify before importing the harness, which loads the current engine.
    verifySource(root, false)
    await compare(await import(pathToFileURL(path.join(root, harnessPath, "run.mjs")).href), values.trace)
  }
}

await main().catch(error => {
  console.error(error.message)
  process.exitCode = 1
})
