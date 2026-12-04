import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { readFileSync } from "node:fs"
import test from "node:test"
import { fileURLToPath } from "node:url"
import { adaptBuyFixture } from "./buyFixtureAdapter.js"

const fixturePath = fileURLToPath(new URL("../data/fixtures/set19-buy-adapter/valid.jsonl", import.meta.url))
const cli = fileURLToPath(new URL("../../scripts/adapt-set19-buy-fixture.js", import.meta.url))
const rows = () => readFileSync(fixturePath, "utf8").trim().split("\n").map(JSON.parse)
const verdict = replay => adaptBuyFixture(replay).at(-1)

test("a normalized BUY fixture is ready for an offline check and keeps replay provenance", () => {
  const output = adaptBuyFixture(rows())
  const [, hud, suggestion, result] = output
  assert.equal(hud.observation.source, "replay")
  assert.equal(hud.fixture, "synthetic")
  assert.equal(hud.observation.at.captureStartedAtMs, undefined)
  assert.equal(hud.observation.at.capturedAtMs, undefined)
  assert.equal(suggestion.snapshotId, "hud-7")
  assert.deepEqual(suggestion.at, { frame: 7, pts: 2100 })
  assert.equal(result.stateRevision, 3)
  assert.equal(result.expiresAtMs, 350)
  assert.equal(result.verdict, "ready_in_fixture")
  assert.equal(result.live, "NOT_RUN")
  assert.deepEqual(output.map(row => row.type), ["fixtureSession", "hud", "suggestion", "fixtureVerdict"])
})

test("missing capture clock, invalid time base and missing planning context block the fixture", () => {
  for (const alter of [row => delete row.fixtureCapture.capturedAtMs,
    row => row.observation.at.timeBase = [1, 0]]) {
    const replay = rows()
    alter(replay[1])
    assert.equal(verdict(replay).reason, "invalid_fixture_hud")
  }
  const replay = rows()
  replay[1].observation.context = null
  assert.equal(verdict(replay).reason, "hud_does_not_match_card")
})

test("a wrong card, inconsistent HUD evidence and pre-withdrawn frame are blocked", () => {
  for (const [field, value] of [["unitId", "wrong-unit"], ["slot", 1], ["stateRevision", 2]]) {
    const replay = rows()
    replay[2][field] = value
    assert.equal(verdict(replay).reason, "suggestion_does_not_match_case")
  }
  for (const alter of [row => row.at.pts++, row => row.shopVersion++, row => row.goldCost++]) {
    const replay = rows()
    alter(replay[2])
    assert.equal(verdict(replay).reason, "hud_does_not_match_card")
  }
  const replay = rows()
  replay.splice(1, 0, { type: "invalidate", fixtureAtMs: 101, suggestionFrame: 7, reason: "shop_changed" })
  assert.equal(verdict(replay).reason, "withdrawn_or_old_shop_suggestion")
})

test("the fixture checks both TTL limits at the exact deadline and validates the emit clock", () => {
  const atCaptureCap = rows()
  atCaptureCap[1].fixtureCapture.startedAtMs = 90
  atCaptureCap[3].fixtureAtMs = 340
  assert.equal(verdict(atCaptureCap).reason, "stale_suggestion")
  const atMediaCap = rows()
  atMediaCap[2].validUntilMediaMs = 300
  atMediaCap[3].fixtureAtMs = 300
  assert.equal(verdict(atMediaCap).reason, "stale_suggestion")
  const invalid = rows()
  invalid[2].emittedAtMs = 121
  assert.equal(verdict(invalid).reason, "suggestion_clock_or_ttl_invalid")
})

test("an eligible context heartbeat before the check still blocks the accepted card", () => {
  const replay = rows()
  const { at, ...context } = replay[1].observation.context
  replay.splice(3, 0, { type: "contextObservation", fixtureAtMs: 121, ...at, ...context })
  assert.equal(verdict(replay).reason, "card_or_context_changed_before_input")
})

test("new HUD before the check blocks the card even with the same shop and context", () => {
  const changed = rows()
  const freshHud = structuredClone(changed[1])
  freshHud.fixtureAtMs = 123
  freshHud.observation.at.frame++
  freshHud.observation.at.pts++
  changed.splice(3, 0, freshHud)
  assert.equal(verdict(changed).reason, "hud_changed_before_input")
})

test("an invalidate without a reason still withdraws the matching card as unspecified", () => {
  const replay = rows()
  replay.splice(3, 0, { type: "invalidate", fixtureAtMs: 121, suggestionFrame: 7, stateRevision: 3 })
  const output = adaptBuyFixture(replay)
  assert.equal(output.at(-1).reason, "invalidated_before_input")
  assert.equal(output.find(row => row.type === "invalidate")?.reason, "unspecified")
})

test("an invalidate without a reason still rejects a different frame or revision", () => {
  for (const [suggestionFrame, stateRevision] of [[8, 3], [7, 4]]) {
    const replay = rows()
    replay.splice(3, 0, { type: "invalidate", fixtureAtMs: 121, suggestionFrame, stateRevision })
    const output = adaptBuyFixture(replay)
    assert.equal(output.at(-1).reason, "invalidate_identity_mismatch")
    assert.equal(output.some(row => row.type === "invalidate"), false)
  }
})

test("a malformed invalidate reason is logged as unspecified without changing the verdict", () => {
  for (const reason of [null, "", "Shop_Changed", "shop_changed\n", "x".repeat(61)]) {
    const replay = rows()
    replay.splice(3, 0, { type: "invalidate", fixtureAtMs: 121, suggestionFrame: 7, stateRevision: 3, reason })
    const output = adaptBuyFixture(replay)
    assert.equal(output.at(-1).reason, "invalidated_before_input")
    assert.equal(output.find(row => row.type === "invalidate")?.reason, "unspecified")
  }
})

test("invalidate must identify the same frame and any supplied revision", () => {
  for (const [suggestionFrame, stateRevision, expected] of [
    [8, 3, "invalidate_identity_mismatch"], [7, 4, "invalidate_identity_mismatch"],
    [7, 3, "invalidated_before_input"], [7, undefined, "invalidated_before_input"],
  ]) {
    const replay = rows()
    replay.splice(3, 0, { type: "invalidate", fixtureAtMs: 121, suggestionFrame, stateRevision, reason: "shop_changed" })
    const output = adaptBuyFixture(replay)
    assert.equal(output.at(-1).reason, expected)
    assert.equal(output.find(row => row.type === "invalidate")?.reason,
      expected === "invalidated_before_input" ? "shop_changed" : undefined)
  }
})

test("screen provenance, injected dispatch and out-of-order fixture timestamps are rejected", () => {
  const screen = rows()
  screen[1].observation.source = "screen"
  assert.throws(() => adaptBuyFixture(screen), /screen input/)
  const dispatch = rows()
  dispatch.splice(3, 0, { type: "actionDispatched", fixtureAtMs: 121 })
  assert.throws(() => adaptBuyFixture(dispatch), /unsupported fixture event/)
  const reversed = rows()
  reversed[3].fixtureAtMs = 100
  assert.throws(() => adaptBuyFixture(reversed), /nondecreasing/)
})

test("the CLI produces synthetic JSONL on stdout", () => {
  const result = spawnSync(process.execPath, [cli, "--fixture", fixturePath], { encoding: "utf8" })
  assert.equal(result.status, 0, result.stderr)
  const output = result.stdout.trim().split("\n").map(JSON.parse)
  assert.equal(output.at(-1).verdict, "ready_in_fixture")
  assert.equal(output.at(-1).live, "NOT_RUN")
})
