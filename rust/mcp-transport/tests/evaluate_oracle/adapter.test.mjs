import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { mkdtempSync, readFileSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { test } from "node:test"
import { fileURLToPath } from "node:url"
import { renderReport, routeEvaluation } from "./adapter.mjs"

const binary = process.env.TFT_EVALUATE_TRACE_BIN
assert.ok(binary, "TFT_EVALUATE_TRACE_BIN must point to the pinned #54 CLI")
const root = fileURLToPath(new URL("../../../../", import.meta.url))
const cases = JSON.parse(readFileSync(new URL("./cases.json", import.meta.url), "utf8"))
const expected = JSON.parse(readFileSync(new URL("./expected.json", import.meta.url), "utf8"))
const nodeRoutes = {
  "invalid-shop-length": "schema",
  "invalid-required-and-nested-fields": "schema",
  "xp-outscores-buy": "xp",
  "roll-uses-remaining-budget": "roll",
  "bench-sell-outside-slice": "sell",
  "guide-levels-default": "xp",
  "wide-level-default-rejected": "schema",
  "guide-levels-custom": "custom-config",
  "wide-level-profile-accepted": "custom-config",
  "profile-cost-bound": "custom-config",
}

test("default buy/hold fixture matches the full Node MCP wire from real Rust trace", async () => {
  const group = cases.groups.find(group => group.id === "default")
  const recorded = expected.groups.find(group => group.id === "default")
  const results = group.cases.filter(request => !Object.hasOwn(nodeRoutes, request.id))
  assert.equal(results.length, 6)
  for (const request of results) {
    const routed = await routeEvaluation(binary, group, request)
    assert.equal(routed.route, "prototype", request.id)
    const frame = renderReport(request.id, routed.report)
    assert.deepEqual(frame, recorded.responses.find(response => response.id === request.id), request.id)
  }
})

test("route decisions delegate schema errors, competing winners and custom config to Node", async () => {
  let verified = 0
  for (const group of cases.groups) {
    for (const request of group.cases) {
      if (!Object.hasOwn(nodeRoutes, request.id)) continue
      assert.deepEqual(await routeEvaluation(binary, group, request), {
        route: "node", reason: nodeRoutes[request.id],
      }, request.id)
      verified++
    }
  }
  assert.equal(verified, Object.keys(nodeRoutes).length)
})

function oracleFrames(requests) {
  const dir = mkdtempSync(join(tmpdir(), "tft-evaluate-adapter-"))
  try {
    const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !/^TFT_/i.test(key)))
    const input = requests.map(({ id, arguments: args }) => JSON.stringify({
      jsonrpc: "2.0", id, method: "tools/call", params: { name: "tft_evaluate_state", arguments: args },
    })).join("\n") + "\n"
    const node = spawnSync(process.execPath, [join(root, "src/mcp/server.js")], {
      cwd: root, input, encoding: "utf8", timeout: 8000,
      env: { ...env, TFT_SOURCE: "replay", TFT_INTERVAL_MS: "60000", TFT_LOG: join(dir, "decisions.jsonl") },
    })
    assert.ifError(node.error)
    assert.equal(node.status, 0, node.stderr)
    return new Map(node.stdout.trim().split("\n").map(line => {
      const frame = JSON.parse(line)
      return [frame.id, frame]
    }))
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

function resultBody(frame) {
  assert.equal(frame.result.isError, undefined)
  return JSON.parse(frame.result.content[0].text)
}

test("raw scores preserve full Node MCP wire for rounding and roll threshold", async () => {
  const requests = [
    {
      id: "double-rounding",
      arguments: { level: null, gold: 2, stage: 2, hp: 80,
        shop: [{ id: "Tiny", cost: 1, priority: 0.0115 }, null, null, null, null] },
    },
    {
      id: "roll-threshold",
      arguments: { level: 7, gold: 14, stage: 4, hp: 80,
        shop: [{ id: "Offer", cost: 3, price: 1, priority: 0.4 }, null, null, null, null],
        target: { id: "Target", cost: 3, copiesLeft: 18, champsAtCost: 1,
          priority: (0.4501 + 0.5) / (0.92224 * 0.8) } },
    },
  ]
  const node = oracleFrames(requests)
  const bodies = []
  for (const request of requests) {
    const routed = await routeEvaluation(binary, {}, request)
    assert.equal(routed.route, "prototype", request.id)
    const actual = renderReport(request.id, routed.report)
    assert.deepEqual(actual, node.get(request.id), request.id)
    bodies.push(resultBody(actual))
  }
  assert.match(bodies[0].text, /điểm 0\.00/)
  assert.equal(bodies[0].candidates.find(c => c.action === "buy" && c.slot === 0).score, 0.005)
  assert.match(bodies[1].text, /Mua trước rồi mới roll/)
  assert.equal(bodies[1].candidates.find(c => c.action === "roll").score, 0.45)
})
