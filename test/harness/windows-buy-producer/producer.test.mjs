import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { fileURLToPath } from "node:url"
import test from "node:test"
import { buySmoke } from "../../../scripts/produce-set19-buy-smoke.js"
import { createHudRollDecider } from "../../../src/replay/realtimeReplay.js"

const fixtureConfig = JSON.parse(fs.readFileSync(new URL("../../../src/data/fixtures/set19-live-roll/config.json", import.meta.url)))
const decision = { ...fixtureConfig, rollContext: {}, purchaseMode: "visible_bench" }
const sample = {
  source: "replay", streamId: "synthetic-buy-smoke", frame: 7, pts: 2100, timeBase: [1, 1000],
  geometry: { size: [24, 16], origin: [0, 0] },
  context: { frame: 7, pts: 2100, phase: "planning", view: "self", eligible: true, reason: "fixture" },
  hud: {
    set: 19, patch: "19.1", hudDetected: true, gold: 2, hp: 82, level: 3, stage: 1, round: 4, benchFreeSlot: 4,
    shopSlots: [{ id: "ekko", cost: 3, price: 1 }, ...Array.from({ length: 4 }, () => ({ kind: "empty" }))],
  },
}

function check() {
  let time = 1000
  const rendered = [], sent = []
  const now = () => time
  const gate = buySmoke({ mode: "fixture", now, decide: createHudRollDecider(decision, { now }),
    render: event => rendered.push(event), send: rows => sent.push(...rows) })
  function ack(change = {}) {
    const { action, at, stateRevision, emittedAtMs } = rendered[0]
    gate.ack({ type: "suggestionWritten", action, frame: at.frame, pts: at.pts, stateRevision, emittedAtMs,
      receivedAtMs: emittedAtMs, writtenAtMs: now(), ...change })
  }
  return { gate, ack, rendered, sent, advance: ms => { time += ms } }
}

function nextFrame(hud) {
  return { ...sample, frame: 8, pts: 2150, context: { ...sample.context, frame: 8, pts: 2150 }, hud }
}

test("ARMED and matching ack release exactly one HUD/card with replay provenance", () => {
  const { gate, ack, sent, rendered, advance } = check()
  gate.frame(sample)
  assert.deepEqual(rendered, [])
  gate.arm()
  gate.frame(sample)
  assert.equal(rendered.length, 1)
  assert.deepEqual(sent, [])
  advance(5)
  ack()
  ack()
  assert.deepEqual(sent.map(row => row.type), ["hud", "suggestion"])
  assert.equal(sent[0].observation.source, "replay")
  assert.equal(sent[0].observation.at.captureStartedAtMs, undefined)
  assert.equal(sent[1].source, "replay")
  assert.equal(sent[0].capturedShopVersion, sent[1].shopVersion)
  advance(10)
  gate.frame(nextFrame({ ...sample.hud, gold: 1, shopSlots: Array.from({ length: 5 }, () => ({ kind: "empty" })) }))
  assert.deepEqual(sent.map(row => row.type), ["hud", "suggestion", "hud", "invalidate"])
  assert.equal(sent[3].suggestionFrame, sent[1].at.frame)
  assert.equal(sent[3].stateRevision, sent[1].stateRevision)
  assert.equal(sent[3].reason, "shop_changed")
})

test("duplicate, source replacement, newer capture, wrong ack and stale ack fail closed", () => {
  for (const [expected, change] of [
    ["duplicate_or_old_frame", ({ gate }) => gate.frame(sample)],
    ["frame_source_changed", ({ gate }) => gate.frame({ ...nextFrame(sample.hud), streamId: "replacement" })],
    ["new_frame_before_ack", ({ gate }) => gate.frame(nextFrame(sample.hud))],
    ["new_frame_before_ack", ({ gate }) => gate.captureStarted()],
    ["ack_identity_or_clock_mismatch", ({ ack }) => ack({ frame: 8 })],
    ["ack_identity_or_clock_mismatch", ({ ack }) => ack({ pts: 2150 })],
    ["ack_identity_or_clock_mismatch", ({ ack }) => ack({ stateRevision: 2 })],
    ["stale_suggestion", ({ advance, ack }) => { advance(250); ack() }],
  ]) {
    const state = check()
    state.gate.arm()
    state.gate.frame(sample)
    change(state)
    assert.equal(state.gate.outcome, expected)
    assert.deepEqual(state.sent, [])
    assert.equal(state.rendered[1].type, "invalidate")
  }
})

test("a replay source cannot carry a live capture clock and a missing offer stays unknown", () => {
  const state = check()
  state.gate.arm()
  state.gate.frame({ ...sample, captureStartedAtMs: 1000, capturedAtMs: 1001 })
  assert.equal(state.gate.outcome, "invalid_provenance")
  assert.deepEqual(state.sent, [])

  const { gate, ack, sent } = check()
  gate.arm()
  gate.frame(sample)
  ack()
  gate.frame(nextFrame({ ...sample.hud, shopSlots: [] }))
  assert.equal(sent.at(-1).observation.shop[0].status, "unknown")
  assert.equal(sent.some(row => row.type === "actionObserved" || row.type === "invalidate"), false)
})

test("the Windows envelope rejects a stale clock or a different HWND inside the producer", () => {
  const window = { hwnd: 17, pid: 25, title: "TFT" }
  const now = () => 1000
  const screen = { ...sample, source: "screen", captureStartedAtMs: 950, capturedAtMs: 975,
    geometry: { ...sample.geometry, window } }
  for (const [frame, expected] of [
    [{ ...screen, captureStartedAtMs: 750 }, "stale_capture"],
    [{ ...screen, geometry: { ...screen.geometry, window: { ...window, hwnd: 18 } } }, "window_or_clock_mismatch"],
  ]) {
    const fail = () => assert.fail("invalid screen record reached output")
    const gate = buySmoke({ mode: "windows", window, now, decide: fail, render: fail, send: fail })
    gate.arm()
    gate.frame(frame)
    assert.equal(gate.outcome, expected)
  }
})

test("fixture CLI waits for real renderer timing and writes a separate replay feed", t => {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "tft-producer-"))
  t.after(() => fs.rmSync(scratch, { recursive: true, force: true }))
  const cfg = path.join(scratch, "config.json"), frames = path.join(scratch, "frames.jsonl")
  const events = path.join(scratch, "events.jsonl"), timings = path.join(scratch, "timings.jsonl")
  fs.writeFileSync(cfg, JSON.stringify({ decision }))
  fs.writeFileSync(frames, JSON.stringify(sample) + "\n")
  const cli = fileURLToPath(new URL("../../../scripts/produce-set19-buy-smoke.js", import.meta.url))
  const run = spawnSync(process.execPath, [cli, "--fixture", frames, "--config", cfg, "--events", events,
    "--timings", timings], { input: "ARMED\n", encoding: "utf8", timeout: 5000 })
  assert.ifError(run.error)
  assert.equal(run.status, 0, run.stderr)
  const [hud, card] = fs.readFileSync(events, "utf8").trim().split("\n").map(JSON.parse)
  const ack = JSON.parse(fs.readFileSync(timings, "utf8"))
  assert.deepEqual([ack.frame, ack.pts, ack.stateRevision, ack.emittedAtMs],
    [card.at.frame, card.at.pts, card.stateRevision, card.emittedAtMs])
  assert.equal(hud.observation.source, "replay")
  assert.equal(hud.observation.at.capturedAtMs, undefined)
  const externalRunner = process.env.TFT_SMOKE_RUNNER_ROOT
  if (externalRunner) {
    const probe = spawnSync(process.platform === "win32" ? "python" : "python3", ["-B", "-c", `
import json, sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
from run import BuyCase, StopCase
directory = Path(sys.argv[2])
hud, card, invalidate = map(json.loads, (directory / "events.jsonl").read_text(encoding="utf-8").splitlines())
assert invalidate["suggestionFrame"] == card["at"]["frame"]
config = {key: card[key] for key in ("slot", "stateRevision", "unitId")}
clock = SimpleNamespace(wall_ms=card["emittedAtMs"], wall_at=lambda _: card["emittedAtMs"] + 1)
log = []
case = BuyCase(config, clock, False, lambda kind, **_: log.append(kind), directory)
try:
    case.read([hud, card, invalidate])
except StopCase as exc:
    assert str(exc) == "matching_screen_hud_required", str(exc)
    assert not case.attempted and case.card is None and not log
else:
    raise AssertionError("replay fixture passed runner screen gate")
`, path.join(externalRunner, "test/harness/windows-buy-loop"), scratch], { encoding: "utf8" })
    assert.ifError(probe.error)
    assert.equal(probe.status, 0, probe.stderr)
    t.diagnostic("#70 rejected the producer's replay feed before any attempt")
  }
})
