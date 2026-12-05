import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { mkdtempSync, readFileSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { test } from "node:test"
import { fileURLToPath } from "node:url"

const root = fileURLToPath(new URL("../../../../", import.meta.url))
const oracle = join(root, "src/mcp/server.js")
const router = fileURLToPath(new URL("./router.mjs", import.meta.url))
const profile = fileURLToPath(new URL("./profile.json", import.meta.url))
const cases = JSON.parse(readFileSync(new URL("./cases.json", import.meta.url), "utf8"))
const expected = JSON.parse(readFileSync(new URL("./expected.json", import.meta.url), "utf8"))
const binary = process.env.TFT_EVALUATE_TRACE_BIN
assert.ok(binary, "TFT_EVALUATE_TRACE_BIN must point to the pinned #54 CLI")

const rustIds = new Set([
  "sufficient", "tie-slot-order", "optional-unknown", "missing-gold-declines",
  "buy-before-roll", "unknown-fields-stripped",
])

function call(id, name, args) {
  return { jsonrpc: "2.0", id, method: "tools/call", params: { name, arguments: args } }
}

function run(entry, frames, group, { traceBinary = binary, expectedIds } = {}) {
  const dir = mkdtempSync(join(tmpdir(), "tft-evaluate-router-"))
  try {
    const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !/^TFT_/i.test(key)))
    Object.assign(env, {
      TFT_SOURCE: "replay", TFT_INTERVAL_MS: "60000", TFT_LOG: join(dir, "decisions.jsonl"),
      TFT_EVALUATE_TRACE_BIN: traceBinary,
    })
    if (group.rules) env.TFT_RULES = group.rules
    if (group.profile) env.TFT_PROFILE_FILE = profile
    if (group.patch) env.TFT_PATCH = group.patch

    const input = frames.map(frame => JSON.stringify(frame)).join("\n") + "\n"
    const result = spawnSync(process.execPath, [entry], {
      cwd: root, input, env, encoding: "utf8", timeout: 15000,
    })
    assert.ifError(result.error)
    assert.equal(result.status, 0, result.stderr)
    const lines = result.stdout.trimEnd().split(/\r?\n/)
    const responses = new Map(lines.map(line => {
      const frame = JSON.parse(line)
      return [frame.id, { frame, line }]
    }))
    const ids = expectedIds ?? frames.filter(frame => Object.hasOwn(frame, "id")).map(frame => frame.id)
    assert.equal(lines.length, ids.length, result.stdout)
    assert.deepEqual(new Set(responses.keys()), new Set(ids))
    return { responses, stderr: result.stderr }
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

const initialize = {
  jsonrpc: "2.0", id: 0, method: "initialize",
  params: { protocolVersion: "2025-11-25", capabilities: {},
    clientInfo: { name: "evaluate-router-test", version: "1" } },
}

function session(calls, initialization = initialize) {
  return [
    initialization,
    { jsonrpc: "2.0", method: "notifications/initialized" },
    ...calls,
  ]
}

function runParityBatches(entry, calls, group) {
  const responses = new Map()
  let stderr = ""
  // Each subprocess receives its initialize request plus up to three calls.
  for (let offset = 0; offset < calls.length; offset += 3) {
    const batch = run(entry, session(calls.slice(offset, offset + 3)), group)
    for (const [id, response] of batch.responses) responses.set(id, response)
    stderr += batch.stderr
  }
  return { responses, stderr }
}

test("stdio routes default buy/hold locally and relays the original Node wire for other requests", () => {
  let rustCount = 0
  let nodeCount = 0
  for (const group of cases.groups) {
    const forwarded = [
      { jsonrpc: "2.0", id: "list", method: "tools/list" },
      { jsonrpc: "2.0", id: "ping", method: "ping" },
      call("other-interest", "tft_interest", { gold: 34 }),
      call("other-rules", "tft_rules", {}),
      call("unknown-tool", "missing-router-tool", {}),
    ]
    const calls = group.cases.map(({ id, arguments: args }) => call(id, "tft_evaluate_state", args))
    const requests = [...forwarded, ...calls]
    const direct = runParityBatches(oracle, requests, group)
    const routed = runParityBatches(router, requests, group)
    const recorded = expected.groups.find(record => record.id === group.id)

    for (const request of [initialize, ...requests]) {
      const actual = routed.responses.get(request.id)
      const node = direct.responses.get(request.id)
      const usedRust = group.id === "default" && rustIds.has(request.id)
      const marker = `test router: rust ${JSON.stringify(request.id)}\n`
      assert.equal(routed.stderr.includes(marker), usedRust, request.id)
      if (usedRust) {
        assert.deepEqual(actual.frame, node.frame, request.id)
        rustCount++
      } else {
        assert.equal(actual.line, node.line, request.id)
        if (request.params?.name === "tft_evaluate_state") nodeCount++
      }
      const frozen = recorded.responses.find(response => response.id === request.id)
      if (frozen) assert.deepEqual(actual.frame, frozen, request.id)
    }
    assert.doesNotMatch(routed.stderr, /adapter failed/)
  }
  assert.equal(rustCount, 6)
  assert.equal(nodeCount, 10)
})

test("hit chance keeps Node descriptor, validation and odds for the default and custom profile", () => {
  const list = { jsonrpc: "2.0", id: "list", method: "tools/list" }
  const chance = (id, level, cost) => call(id, "tft_hit_chance", { level, cost, copiesLeft: 6 })
  const requests = [list, chance("level-12", 12, 1), chance("cost-5", 8, 5), chance("level-8", 8, 1)]
  for (const [groupId, levelCap, costCap, hitChance] of [["default", 11, 5, 0.014], ["profile", 12, 1, 0.098]]) {
    const group = cases.groups.find(group => group.id === groupId)
    if (groupId === "profile") assert.equal(group.patch, "1.0")
    const direct = runParityBatches(oracle, requests, group)
    const routed = runParityBatches(router, requests, group)
    for (const { id } of requests) {
      assert.equal(routed.responses.get(id).line, direct.responses.get(id).line, `${groupId}: ${id}`)
    }
    assert.doesNotMatch(routed.stderr, /test router: rust |adapter failed/)

    const result = id => routed.responses.get(id).frame.result
    const descriptor = result("list").tools.find(tool => tool.name === "tft_hit_chance")
    const { level, cost } = descriptor.inputSchema.properties
    assert.deepEqual([level.maximum, cost.maximum], [levelCap, costCap], groupId)
    const rejected = groupId === "profile" ? "cost-5" : "level-12"
    const accepted = groupId === "profile" ? "level-12" : "cost-5"
    assert.equal(result(rejected).isError, true, `${groupId}: ${rejected}`)
    assert.match(result(rejected).content[0].text,
      groupId === "profile" ? /expected number to be <=1 at cost/ : /expected number to be <=11 at level/)
    assert.equal(result(accepted).isError, undefined, `${groupId}: ${accepted}`)
    assert.equal(JSON.parse(result("level-8").content[0].text).hitChance, hitChance, groupId)
  }
})

test("an adapter launch failure returns only the real Node response for that ID", () => {
  const group = cases.groups.find(group => group.id === "default")
  const dir = mkdtempSync(join(tmpdir(), "tft-missing-trace-"))
  try {
    const id = 42
    const [{ arguments: args }] = group.cases
    const frames = session([call(id, "tft_evaluate_state", args)])
    const direct = run(oracle, frames, group)
    const failed = run(router, frames, group, { traceBinary: join(dir, "missing-trace-binary") })
    assert.match(failed.stderr, /test router: adapter failed, using Node 42/)
    assert.doesNotMatch(failed.stderr, /test router: rust /)
    assert.equal(failed.responses.get(id).line, direct.responses.get(id).line)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test("the pinned Node oracle suppresses a cancelled reply and ignores falsy IDs", () => {
  const group = cases.groups.find(group => group.id === "default")
  const calls = [7, "7", 0, ""].map(id => call(id, "tft_evaluate_state", { level: 7, gold: 20, hp: 80, stage: 4 }))
  const cancellations = [7, 0, "", "unknown"].map(requestId => ({
    jsonrpc: "2.0", method: "notifications/cancelled", params: { requestId },
  }))
  const frames = session([...calls, ...cancellations], { ...initialize, id: "init" })
  run(oracle, frames, group, { expectedIds: ["init", "7", 0, ""] })
})
