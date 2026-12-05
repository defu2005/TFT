import assert from "node:assert/strict"
import { execFileSync, spawnSync } from "node:child_process"
import { createHash } from "node:crypto"
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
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
const set19Source = process.env.TFT_TEST_SET19_SOURCE

const rustIds = new Set([
  "sufficient", "tie-slot-order", "optional-unknown", "missing-gold-declines",
  "buy-before-roll", "unknown-fields-stripped",
])

function call(id, name, args) {
  return { jsonrpc: "2.0", id, method: "tools/call", params: { name, arguments: args } }
}

function run(entry, frames, group, { traceBinary = binary, expectedIds, cwd = root, nodeEntry } = {}) {
  const dir = mkdtempSync(join(tmpdir(), "tft-evaluate-router-"))
  try {
    const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !/^TFT_/i.test(key)))
    Object.assign(env, {
      TFT_SOURCE: "replay", TFT_INTERVAL_MS: "60000", TFT_LOG: join(dir, "decisions.jsonl"),
    })
    if (traceBinary) env.TFT_EVALUATE_TRACE_BIN = traceBinary
    if (nodeEntry) env.TFT_TEST_NODE_ENTRY = nodeEntry
    if (group.rules) env.TFT_RULES = group.rules
    if (group.profileFile || group.profile) env.TFT_PROFILE_FILE = group.profileFile ?? profile
    if (group.patch) env.TFT_PATCH = group.patch

    const input = frames.map(frame => JSON.stringify(frame)).join("\n") + "\n"
    const result = spawnSync(process.execPath, [entry], {
      cwd, input, env, encoding: "utf8", timeout: 15000,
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
  assert.ok(binary, "TFT_EVALUATE_TRACE_BIN must point to the pinned #54 CLI")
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

test("Set 19 hit chance relays the four pinned Node MCP frames", {
  skip: !set19Source && "Set TFT_TEST_SET19_SOURCE to a repository containing PR #62 head",
}, () => {
  const oracleRoot = process.env.TFT_TEST_NODE_ORACLE_ROOT
  assert.ok(oracleRoot, "Set TFT_TEST_NODE_ORACLE_ROOT to the pinned Node checkout")
  const git = (cwd, ...args) => execFileSync("git", args, { cwd })
  assert.equal(git(oracleRoot, "rev-parse", "HEAD").toString().trim(), "013450a6d57ad766401660e6999fa92f99cceb42")
  git(oracleRoot, "diff", "--exit-code", "HEAD", "--", "src", "package.json", "package-lock.json")

  const source = "0653c8c5f146bc27dc33bb01f7c95acaa72ba8a7:src/data/fixtures/set19-replay.demo.json"
  assert.equal(git(set19Source, "rev-parse", source).toString().trim(), "496b07eaba43a127962cf14d513c97129b604084")
  const fixture = git(set19Source, "show", source)
  // Byte offsets in the pinned blob preserve spelling, whitespace, and field order.
  const bytes = fixture.subarray(11402, 12085)
  assert.equal(createHash("sha256").update(bytes).digest("hex"), "ac36f6a8b423cae5e84658390752eceb25ae19299e16c23232da5847de617a72")
  const { config } = JSON.parse(fixture)
  assert.equal(config.patch, "19.1")
  assert.deepEqual(JSON.parse(bytes), config.profile)

  const dir = mkdtempSync(join(tmpdir(), "tft-set19-profile-"))
  try {
    const profileFile = join(dir, "profile.json")
    writeFileSync(profileFile, bytes)
    const group = { profileFile, patch: config.patch }
    const frames = session([
      { jsonrpc: "2.0", id: "descriptor", method: "tools/list" },
      call("valid", "tft_hit_chance", { level: 8, cost: 4, copiesLeft: 6 }),
      call("outside-cost", "tft_hit_chance", { level: 8, cost: 6, copiesLeft: 6 }),
    ], { ...initialize, params: { ...initialize.params, clientInfo: { name: "set19-profile-probe", version: "1" } } })
    const nodeEntry = join(oracleRoot, "src", "mcp", "server.js")
    const direct = run(nodeEntry, frames, group, { cwd: oracleRoot })
    const routed = run(router, frames, group, { nodeEntry, traceBinary: join(dir, "unexpected-rust-cli") })
    const frozen = readFileSync(new URL("./set19-hit-chance.expected.jsonl", import.meta.url), "utf8").trimEnd().split(/\r?\n/)
    assert.equal(frozen.length, 4)
    for (const line of frozen) {
      const { id } = JSON.parse(line)
      assert.equal(direct.responses.get(id)?.line, line, `Node oracle: ${id}`)
      assert.equal(routed.responses.get(id)?.line, line, `custom router: ${id}`)
    }
    assert.equal(new Set(frozen.map(line => JSON.parse(line).id)).size, 4)
    assert.doesNotMatch(routed.stderr, /test router: rust |adapter failed/)
  } finally {
    rmSync(dir, { recursive: true, force: true })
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
