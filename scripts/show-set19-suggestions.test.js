import assert from "node:assert/strict"
import { spawn, spawnSync } from "node:child_process"
import { once } from "node:events"
import { mkdtempSync, readFileSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { fileURLToPath } from "node:url"
import test from "node:test"

const script = fileURLToPath(new URL("./show-set19-suggestions.js", import.meta.url))
const ndjson = (...events) => events.map(event => JSON.stringify(event)).join("\n") + "\n"

function suggestion(revision, fields = {}) {
  const mediaTimeMs = revision * 100
  return { type: "suggestion", action: "buy", unitId: "varus", slot: 2, goldCost: 1,
    at: { frame: revision + 10, pts: mediaTimeMs * 1000 }, mediaTimeMs, stateRevision: revision,
    validUntilMediaMs: mediaTimeMs + 1000, emittedAtMediaMs: mediaTimeMs + 30,
    evidenceIds: ["configured-catalog", `hud-${revision + 10}`], ...fields }
}

function run(...events) {
  const result = spawnSync(process.execPath, [script], { input: ndjson(...events), encoding: "utf8" })
  assert.equal(result.status, 0, result.stderr)
  return result.stdout
}

test("displays the action, target, cost and source for each supported suggestion", () => {
  const output = run(suggestion(1), suggestion(2, { action: "roll", targetId: "draven", goldCost: 0,
    assumptions: { benchSpace: "assumed" } }),
  suggestion(3, { action: "xp", goldCost: 4, xpRemaining: 26 }),
  suggestion(4, { action: "position", unitId: "galio", opponentId: "player-a",
    goldCost: undefined, evidenceIds: undefined, from: { row: 3, col: 4 }, to: { row: 3, col: 3 },
    condition: "if_facing_scouted_opponent", scoutEvidence: { id: "braum",
      beforeAt: { frame: 6, pts: 6000 }, afterAt: { frame: 8, pts: 8000 } } }))
  assert.match(output, /Buy Varus · Shop slot 2\nCost 1 gold/)
  assert.match(output, /Roll once · Target Draven\nCost 0 gold/)
  assert.match(output, /Bench space assumed/)
  assert.match(output, /Buy XP once · 26 XP to next level\nCost 4 gold/)
  assert.match(output, /Move Galio · Row 4, column 5 → row 4, column 4\nNo gold cost/)
  assert.match(output, /If facing player-a/)
  assert.match(output, /HUD frame 11 · PTS 100000 · Revision 1\nEvidence configured-catalog, hud-11/)
  assert.match(output, /Scouted Braum · frame 6 \(PTS 6000\) → frame 8 \(PTS 8000\)/)
})

test("refreshes the original suggestion without displaying a duplicate", () => {
  const output = run(suggestion(1), { type: "suggestionRefresh", at: { frame: 12, pts: 150000 },
    suggestionFrame: 11, stateRevision: 1, emittedAtMediaMs: 180, validUntilMediaMs: 1150 },
  { type: "invalidate", reason: "shop_covered", suggestionFrame: 11, emittedAtMediaMs: 200 })
  assert.equal(output.match(/Buy Varus/g)?.length, 1)
  assert.match(output, /No active suggestion · shop covered/)
  assert.doesNotMatch(output, /stream ended/)
})

test("ignores old invalidations and revisions without reviving withdrawn advice", () => {
  const output = run(suggestion(1), suggestion(2, { at: { frame: 11, pts: 100000 }, unitId: "vayne" }),
  { type: "invalidate", reason: "old frame", suggestionFrame: 10, emittedAtMediaMs: 245 },
  { type: "invalidate", reason: "old revision", suggestionFrame: 11, stateRevision: 1, emittedAtMediaMs: 255 },
  { type: "invalidate", reason: "old timestamp", suggestionFrame: 11, emittedAtMediaMs: 150 },
  { type: "invalidate", reason: "economy_changed", suggestionFrame: 11, emittedAtMediaMs: 300 },
  { type: "suggestionRefresh", suggestionFrame: 11, stateRevision: 2, emittedAtMediaMs: 310, validUntilMediaMs: 1400 },
  suggestion(2, { unitId: "vayne" }), suggestion(1))
  assert.deepEqual(output.split("\n").filter(line => /^(Buy |No active)/.test(line)), [
    "Buy Varus · Shop slot 2", "Buy Vayne · Shop slot 2", "No active suggestion · economy changed",
  ])
})

test("a refresh extends the live deadline, and silence eventually clears the display", { timeout: 2500 }, async t => {
  const child = spawn(process.execPath, [script])
  t.after(() => child.kill())
  const exited = once(child, "exit")
  let output = ""
  let shownAt
  const expired = new Promise(resolve => child.stdout.setEncoding("utf8").on("data", chunk => {
    output += chunk
    if (shownAt === undefined && output.includes("Buy Varus")) {
      shownAt = performance.now()
      child.stdin.write(ndjson({ type: "suggestionRefresh", suggestionFrame: 11, stateRevision: 1,
        emittedAtMediaMs: 150, validUntilMediaMs: 600 }))
    }
    if (output.includes("state expired")) resolve(performance.now())
  }))
  child.stdin.write(ndjson(suggestion(1, { validUntilMediaMs: 330 })))
  const expiredAt = await Promise.race([expired, exited.then(([code]) => assert.fail(`display exited early (${code})`))])
  assert.ok(expiredAt - shownAt >= 350, output)
  assert.equal(output.match(/Buy Varus/g)?.length, 1)
  assert.match(output, /No active suggestion · state expired/)
  child.stdin.end()
  assert.deepEqual(await exited, [0, null])
})

test("expired suggestions are skipped and an active suggestion is cleared at end of stream", () => {
  const output = run(suggestion(1, { validUntilMediaMs: 130 }), suggestion(2, { unitId: "vayne" }))
  assert.doesNotMatch(output, /Buy Varus/)
  assert.match(output, /Buy Vayne/)
  assert.match(output, /No active suggestion · stream ended/)
})

test("live display drops expired transport events and writes one completion record per card", t => {
  const dir = mkdtempSync(join(tmpdir(), "tft-display-"))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  const timings = join(dir, "timings.jsonl")
  const now = Date.now()
  const result = spawnSync(process.execPath, [script, "--live-clock", "--timings", timings], {
    input: ndjson(suggestion(1, { emittedAtMs: now - 5000 }),
      suggestion(2, { emittedAtMs: now, validUntilMediaMs: 5230 }),
      { type: "suggestionRefresh", suggestionFrame: 12, stateRevision: 2,
        emittedAtMs: now, emittedAtMediaMs: 290, validUntilMediaMs: 6200 }),
    encoding: "utf8",
  })
  assert.equal(result.status, 0, result.stderr)
  assert.equal(result.stdout.match(/Buy Varus/g)?.length, 1)
  const entries = readFileSync(timings, "utf8").trim().split("\n").map(JSON.parse)
  assert.equal(entries.length, 1)
  const [entry] = entries
  assert.equal(entry.type, "suggestionWritten")
  assert.equal(entry.stateRevision, 2)
  assert.equal(entry.frame, 12)
  assert.equal(entry.emittedAtMs, now)
  assert.ok(entry.writtenAtMs >= entry.receivedAtMs && entry.receivedAtMs >= now)
})
