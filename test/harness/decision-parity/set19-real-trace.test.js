import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { existsSync, readFileSync } from "node:fs"
import path from "node:path"
import test from "node:test"
import { ROOT, canonical, evaluateMcp } from "./run.mjs"

const traces = JSON.parse(readFileSync(new URL("./cases/set19-traces.json", import.meta.url), "utf8"))

test("Set 19 trace fixture metadata and cases", () => {
  assert.equal(traces.schema, "tft.set19.decision-traces.v1")
  assert.equal(traces.derived_from_real_snapshots, true)
  assert.equal(traces.counterfactual_edits, true)
  assert.equal(traces.trace_kind, "canonical-replay-shape")
  assert.ok(traces.cases.length >= 6)
  assert.equal(new Set(traces.cases.map(({ id }) => id)).size, traces.cases.length)
})

function chosenBuy(report) {
  const match = /^Mua ô ([1-5]) \(/u.exec(report.text)
  assert.ok(match, report.text)
  const slot = Number(match[1]) - 1
  const candidate = report.candidates.find((row) => row.action === "buy" && row.slot === slot)
  assert.ok(candidate?.score > 0)
  return candidate
}

for (const { id, input, expected } of traces.cases) {
  test(`Set 19 MCP trace: ${id}`, async () => {
    const report = await evaluateMcp(input)
    assert.deepEqual(await evaluateMcp(input), report)
    assert.equal(report.action, expected.action)
    assert.deepEqual(report.factors, {
      gold: input.gold,
      level: input.level,
      stage: input.stage,
      hpUrgent: expected.hpUrgent ?? false,
      shopKnown: input.shop !== null && !expected.unknownSlots,
      targetSet: Boolean(input.target),
    })

    const buys = report.candidates.filter(({ action }) => action === "buy")
    const xp = report.candidates.find(({ action }) => action === "xp")
    const roll = report.candidates.find(({ action }) => action === "roll")
    assert.equal(xp.level, input.level)
    if (expected.xpWanted !== undefined) assert.equal(xp.wanted, expected.xpWanted)
    if (expected.xpScore !== undefined) assert.equal(xp.score, expected.xpScore)
    if (expected.rollScore !== undefined) assert.equal(roll.score, expected.rollScore)
    if (input.shop !== null) assert.deepEqual(buys.map(({ slot }) => slot), [0, 1, 2, 3, 4])

    if (expected.slot !== undefined) {
      const chosen = chosenBuy(report)
      assert.equal(chosen.slot, expected.slot)
      if (input.level === null) assert.equal(chosen.hit, null)
    }
    if (expected.tiedSlots) {
      const strongest = Math.max(...buys.map(({ score }) => score))
      assert.deepEqual(buys.filter(({ score }) => score === strongest).map(({ slot }) => slot), expected.tiedSlots)
      assert.equal(chosenBuy(report).slot, expected.tiedSlots[0])
    }
    if (expected.unknownSlots) {
      const masked = buys.filter(({ unknown }) => unknown)
      assert.deepEqual(masked.map(({ slot }) => slot), expected.unknownSlots)
      for (const slot of masked) {
        assert.equal(slot.score, 0)
        assert.equal(slot.unit, undefined)
      }
      if (expected.action === "buy") {
        assert.ok(!expected.unknownSlots.includes(chosenBuy(report).slot))
      }
    }
    if (expected.declinedBuySlot !== undefined) {
      assert.equal(buys[expected.declinedBuySlot].score, 0)
      assert.equal(roll.free, 1)
      const confirmedZero = await evaluateMcp({ ...input, gold: 0, hudGoldUnknown: false })
      assert.equal(confirmedZero.factors.gold, 0)
      assert.equal(confirmedZero.action, "buy")
      assert.equal(chosenBuy(confirmedZero).slot, expected.declinedBuySlot)
    }
    if (expected.calmHp !== undefined) {
      assert.equal(roll.needs, expected.rollNeeds)
      const calm = await evaluateMcp({ ...input, hp: expected.calmHp })
      assert.equal(calm.factors.hpUrgent, false)
      assert.equal(calm.action, "hold")
    }
  })
}

function rustBinary() {
  const rust = path.join(ROOT, "rust")
  const bin = `tft-decision-core${process.platform === "win32" ? ".exe" : ""}`
  if (process.env.RUST_DECISION_PARITY === "1") {
    const output = execFileSync("cargo", [
      "build", "--manifest-path", "rust/Cargo.toml", "--bin", "tft-decision-core",
      "--message-format=json-render-diagnostics",
    ], { cwd: ROOT, encoding: "utf8", stdio: ["ignore", "pipe", "inherit"], timeout: 180_000 })
    const artifact = output.trim().split("\n").map((line) => JSON.parse(line)).find((message) =>
      message.reason === "compiler-artifact" && message.target.name === "tft-decision-core"
        && message.target.kind.includes("bin") && message.executable)
    assert.ok(artifact, "Cargo did not report the tft-decision-core executable")
    return artifact.executable
  }

  const target = process.env.CARGO_TARGET_DIR
    ? path.resolve(ROOT, process.env.CARGO_TARGET_DIR)
    : path.join(rust, "target")
  return ["debug", "release"].map((profile) => path.join(target, profile, bin)).find(existsSync)
}

function rustDecisionFor(report) {
  if (report.action === "buy") {
    const { slot, score, hit } = chosenBuy(report)
    return { action: "buy", slot, score, hit }
  }
  if (report.action === "hold") return { action: "hold" }

  // The Rust buy/hold CLI reports other winning actions as unsupported in trace mode.
  assert.ok(["xp", "roll", "sell"].includes(report.action), report.action)
  return { action: "unsupported", reason: report.action }
}

test("Set 19 Rust CLI decisions and ordered traces match Node MCP", { timeout: 200_000 }, async (t) => {
  const binary = rustBinary()
  if (!binary) {
    t.skip("tft-decision-core has not been compiled. Set RUST_DECISION_PARITY=1 to build it.")
    return
  }

  for (const { id, input } of traces.cases) {
    await t.test(id, async () => {
      const node = await evaluateMcp(input)
      const rust = JSON.parse(execFileSync(binary, ["--trace"], {
        input: JSON.stringify(input),
        encoding: "utf8",
        timeout: 10_000,
      }))
      // Reuse the parity harness precision for floating-point probabilities.
      const expected = { decision: rustDecisionFor(node), factors: node.factors, candidates: node.candidates }
      assert.deepEqual(JSON.parse(canonical(rust)), JSON.parse(canonical(expected)))
    })
  }
})
