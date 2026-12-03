import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import test from "node:test"

const runner = fileURLToPath(new URL("./run-set19-screen-pilot.js", import.meta.url))
const profile = fileURLToPath(new URL("./hud-campaign/un33d-2946880569-game2-combined-1080p.json", import.meta.url))
const config = fileURLToPath(new URL("../src/data/fixtures/set19-live-game2/auto-context-config.json", import.meta.url))
const run = (...args) => spawnSync(process.execPath, [runner, ...args], { encoding: "utf8", timeout: 10000 })

test("screen pilot refuses to overwrite an existing evidence directory", t => {
  const out = mkdtempSync(join(tmpdir(), "screen-pilot-"))
  t.after(() => rmSync(out, { recursive: true, force: true }))
  const trace = join(out, "capture.jsonl")
  writeFileSync(trace, "previous evidence")
  const result = run("--profile", profile, "--config", config, "--output", out)
  assert.equal(result.status, 1)
  assert.match(result.stderr, /EEXIST/)
  assert.equal(readFileSync(trace, "utf8"), "previous evidence")
})

test("screen pilot keeps the session manifest and failure instead of a successful score", t => {
  const root = mkdtempSync(join(tmpdir(), "screen-pilot-"))
  t.after(() => rmSync(root, { recursive: true, force: true }))
  const badConfig = join(root, "bad-config.json")
  writeFileSync(badConfig, JSON.stringify({ planningWindows: [] }))
  const out = join(root, "run")
  const result = run("--profile", profile, "--config", badConfig, "--output", out, "--seconds", "1")
  assert.equal(result.status, 1)
  const manifest = JSON.parse(readFileSync(join(out, "session.json"), "utf8"))
  assert.equal(manifest.status, "failed")
  const diagnostic = readFileSync(join(out, "capture.stderr.log"), "utf8")
  assert.match(diagnostic, /without manual planning windows/)
  assert.match(manifest.error, /capture/)
  assert.throws(() => readFileSync(join(out, "score.json")), /ENOENT/)
})
