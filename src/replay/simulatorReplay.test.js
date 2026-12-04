import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { createHash } from "node:crypto"
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import test from "node:test"
import { fileURLToPath } from "node:url"
import { parseSimulatorReplay, scoreSimulatorReplay } from "./simulatorReplay.js"

const fixture = fileURLToPath(new URL("../data/fixtures/set19-simulator-replay/actions.jsonl", import.meta.url))
const cli = fileURLToPath(new URL("../../scripts/score-set19-simulator.js", import.meta.url))
const log = readFileSync(fixture, "utf8")

function score(rows) {
  return scoreSimulatorReplay(rows.map((row, index) => ({ row, lineNumber: index + 1 })))
}

const attempt = (row, name) => row.attemptId === name
const summary = rows => Object.fromEntries(rows.map(row => [row.attemptId, [row.verdict, row.reason]]))

test("the synthetic log distinguishes a confirmed BUY from dispatch, failure and ambiguous actions", () => {
  const verdicts = scoreSimulatorReplay(parseSimulatorReplay(log))
  assert.deepEqual(summary(verdicts), {
    "buy-ok": ["matched", "action_confirmed"],
    "duplicate-attempt": ["unsafe_dispatch", "already_dispatched"],
    "no-effect": ["no_effect", "window_reviewed_unchanged"],
    "dispatch-only": ["unknown", "no_conclusive_observation"],
    "changed-before-click": ["unsafe_dispatch", "shop_changed"],
    "stale-alias": ["unsafe_dispatch", "stale_suggestion"],
    "do-different": ["different_action", "other_action_confirmed"],
    "double-action": ["ambiguous", "multiple_actions_or_shared_frame"],
    "ocr-conflict": ["unknown", "observation_conflict"],
    "old-ocr-stale": ["not_dispatched", "stale_suggestion"],
    "capture-lost": ["unknown", "capture_lost"],
    "no-revive-after-capture": ["not_dispatched", "capture_lost"],
    "replaced-before-click": ["unsafe_dispatch", "replaced"],
    expired: ["unsafe_dispatch", "expired"],
  })
  assert.deepEqual(verdicts[0].at, { frame: 10, pts: 2100 })
  assert.equal(verdicts[0].snapshotId, "hud-10")
  assert.equal(verdicts[0].stateRevision, 1)
  assert.equal(verdicts[0].observedAt.pts, 2110)
  assert.deepEqual(verdicts.find(row => attempt(row, "do-different")).observedAction, { kind: "roll" })
  assert.equal(verdicts[3].observedAction, undefined)
})

test("late OCR alone preserves a valid observation; a conflict cannot be undone by repeating it", () => {
  const rows = parseSimulatorReplay(log).map(entry => entry.row)
  const withoutConflict = rows.filter(row => row.type !== "snapshotRejected" || row.reason !== "conflict")
  assert.equal(score(withoutConflict).find(row => attempt(row, "ocr-conflict")).verdict, "matched")

  const conflictAt = rows.findIndex(row => row.type === "snapshotRejected" && row.reason === "conflict")
  const confirmed = rows.find(row => row.type === "actionObserved" && attempt(row, "ocr-conflict"))
  rows.splice(conflictAt + 1, 0, { ...confirmed, tUs: rows[conflictAt].tUs + 1 })
  const verdict = score(rows).find(row => attempt(row, "ocr-conflict"))
  assert.equal(verdict.verdict, "unknown")
  assert.equal(verdict.observedAction, undefined)
})

test("a partial unchanged window and explicit missing evidence stay unknown", () => {
  const rows = parseSimulatorReplay(log).map(entry => entry.row)
  const unchanged = rows.find(row => row.type === "actionObserved" && attempt(row, "no-effect"))
  unchanged.after.capturedUs = 140000
  const laterReport = { ...unchanged, tUs: 160000, after: { ...unchanged.after, capturedUs: 159000 } }
  const withoutFullWindow = score(rows).find(row => attempt(row, "no-effect"))
  assert.equal(withoutFullWindow.verdict, "unknown")
  rows.splice(rows.indexOf(unchanged) + 1, 0,
    { type: "actionObserved", tUs: 156000, attemptId: "no-effect", status: "unknown" }, laterReport)
  assert.equal(score(rows).find(row => attempt(row, "no-effect")).reason, "observation_unknown")
})

test("an extra dispatch before the first effect makes attribution ambiguous", () => {
  const rows = parseSimulatorReplay(log).map(entry => entry.row).slice(0, 6)
  const observation = rows.pop()
  rows.push({ ...rows[3], attemptId: "second", tUs: 4000 },
    { ...rows[4], attemptId: "second", tUs: 5000 }, observation)
  assert.deepEqual(summary(score(rows)), {
    "buy-ok": ["ambiguous", "multiple_actions_or_shared_frame"],
    second: ["unsafe_dispatch", "already_dispatched"],
  })
})

test("recovery needs a newer source frame and an expired emit cannot be revived under a different ID", () => {
  const [session, ready, card, request] = parseSimulatorReplay(log).map(entry => entry.row)
  const expired = { ...card, deadlineUs: card.tUs }
  const alias = { ...card, id: "alias", stateRevision: 2, tUs: 2000 }
  const laterRequest = { ...request, suggestionId: alias.id, tUs: 3000 }
  assert.deepEqual(summary(score([session, ready, expired, alias, laterRequest])),
    { "buy-ok": ["not_dispatched", "stale_suggestion"] })
  assert.throws(() => score([session, ready, card, { ...ready, status: "lost", tUs: 2000 },
    { ...ready, at: card.at, tUs: 3000 }]), /capture recovery requires a newer source frame/)
})

test("reusing an active card ID with conflicting contents withdraws its unused permit", () => {
  const [session, ready, card, request, dispatch] = parseSimulatorReplay(log).map(entry => entry.row)
  const conflicting = { ...card, action: { kind: "roll" }, tUs: request.tUs }
  assert.deepEqual(summary(score([session, ready, card, request, conflicting, dispatch])),
    { "buy-ok": ["unsafe_dispatch", "suggestion_conflict"] })
})

test("malformed clocks, orphan dispatch and dispatch-only evidence fail with a line number", () => {
  const rows = parseSimulatorReplay(log).map(entry => entry.row).slice(0, 6)
  assert.throws(() => parseSimulatorReplay('"valid"\n{'), /line 2: invalid JSON/)
  assert.throws(() => score([...rows, { ...rows[4], tUs: 1000 }]), /line 7: expected nondecreasing tUs/)
  assert.throws(() => score([rows[0], rows[4]]), /line 2: dispatch must refer/)
  rows[5].evidence = "click"
  assert.throws(() => score(rows), /line 6: expected independent/)
})

test("the CLI writes replay verdict JSONL and verifies a Windows bundle's clip hash", t => {
  const run = (...args) => spawnSync(process.execPath, [cli, ...args], { encoding: "utf8" })
  const synthetic = run("--log", fixture)
  assert.equal(synthetic.status, 0, synthetic.stderr)
  assert.equal(parseSimulatorReplay(synthetic.stdout).length, 14)

  const dir = mkdtempSync(join(tmpdir(), "tft-simulator-bundle-"))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const clip = join(dir, "recording.mkv")
  const logFile = join(dir, "session.jsonl")
  // A byte fixture tests binding, not decoding or real Windows capture.
  const bytes = "synthetic clip hash fixture"
  writeFileSync(clip, bytes)
  const rows = parseSimulatorReplay(log).map(entry => entry.row).slice(0, 6)
  Object.assign(rows[0], { source: "windows_recording", clipSha256: createHash("sha256").update(bytes).digest("hex") })
  rows[5].evidence = "clip_review"
  writeFileSync(logFile, "\uFEFF" + rows.map(row => JSON.stringify(row)).join("\r\n"))
  assert.match(run("--log", logFile).stderr, /--clip is required/)
  const replay = run("--log", logFile, "--clip", clip)
  assert.equal(replay.status, 0, replay.stderr)
  assert.equal(JSON.parse(replay.stdout).verdict, "matched")
  writeFileSync(clip, "different bytes")
  const mismatch = run("--log", logFile, "--clip", clip)
  assert.equal(mismatch.status, 1)
  assert.equal(mismatch.stdout, "")
  assert.match(mismatch.stderr, /clip SHA-256 does not match/)
})
