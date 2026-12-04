// Test-only adapter. The expected wire fixtures are read by the tests, never here.
import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { z } from "zod"
import { registerTools } from "../../../../src/mcp/tools.js"

const tool = "tft_evaluate_state"
let inputSchema
registerTools({
  registerTool(name, options) {
    if (name === tool) inputSchema = z.object(options.inputSchema)
  },
}, { coach: null })

export function routeEvaluation(binary, group, request) {
  if (group.profile || group.patch || group.rules) {
    return { route: "node", reason: "custom-config" }
  }
  const state = inputSchema.safeParse(request.arguments)
  if (!state.success) return { route: "node", reason: "schema" }

  // Zod strips unknowns and applies defaults. The core handles nullable HUD state.
  const result = spawnSync(binary, ["--trace"], {
    input: JSON.stringify(state.data), encoding: "utf8", timeout: 5000,
  })
  assert.ifError(result.error)
  assert.equal(result.status, 0, result.stderr)
  const report = JSON.parse(result.stdout)
  if (report.decision.action === "unsupported") {
    return { route: "node", reason: report.decision.reason }
  }
  return { route: "prototype", report }
}

const traceFields = {
  buy: ["action", "slot", "unit", "cost", "price", "score", "hit", "copiesLeft",
    "copiesSource", "interestLoss", "priority", "copiesOwned", "takenByOthers", "unknown", "note"],
  xp: ["action", "score", "level", "wanted", "stage", "note"],
  roll: ["action", "score", "hit", "needs", "free", "rolls", "hitWithin", "note"],
  sell: ["action", "bench", "unit", "sellValue", "score", "makesRoomFor", "note"],
}
const factorFields = ["hpUrgent", "gold", "level", "stage", "shopKnown", "targetSet"]
const estimated = "pool - copiesOwned (ước lượng)"

function orderFields(input, fields) {
  for (const key of Object.keys(input)) assert.ok(fields.includes(key), `unexpected field ${key}`)
  return Object.fromEntries(fields.filter(key => Object.hasOwn(input, key)).map(key => [key, input[key]]))
}

function describeBuy(decision, candidates, roll, caveats) {
  const chosen = candidates.find(c => c.action === "buy" && c.slot === decision.slot)
  assert.ok(chosen)
  const price = chosen.price !== undefined && chosen.price !== chosen.cost
    ? `, giá ${chosen.price ?? "chưa đọc"}` : ""
  const hit = chosen.hit === null ? "xác suất chưa tính (chưa đọc được cấp)"
    : `xác suất gặp ${(decision.hit * 100).toFixed(1)}%`
  let text = `Mua ô ${decision.slot + 1} (${chosen.unit}, cost ${chosen.cost}${price}): điểm ${decision.score.toFixed(2)}, `
    + `${hit}, còn ${chosen.copiesLeft} bản (nguồn số bản: ${chosen.copiesSource}), mất ${chosen.interestLoss} lãi.`
  // The CLI exposes report-rounded scores only. Both uses of score here
  // are provisional until the raw scores or branch are carried across.
  if (roll.score > 0.45 && roll.score > decision.score) {
    text += " Mua trước rồi mới roll, vì roll sẽ thay shop."
  }
  if (chosen.copiesSource === estimated) {
    caveats.push("số bản còn lại là ước lượng vì state không có số bản của người chơi khác")
  }
  return text
}

function describeHold(candidates, xp, roll) {
  const blocked = candidates.filter(c => c.action === "buy" && c.note && c.note !== "ô trống")
  const reasons = [...new Set(blocked.map(c => c.note))].slice(0, 3)
  let text = "Giữ vàng: không có hành động nào vượt ngưỡng."
  if (reasons.length) text += ` Mua: ${reasons.join("; ")}.`
  text += ` XP ${xp.score} (ngưỡng 0.5)${xp.note ? ` — ${xp.note}` : ""}.`
  text += ` Roll ${roll.score} (ngưỡng 0.45)${roll.note ? ` — ${roll.note}` : ""}.`
  if (roll.rolls > 1 && roll.hitWithin > 0) {
    text += ` Roll hết ${roll.rolls} lượt trong ngân sách: ${(roll.hitWithin * 100).toFixed(1)}%.`
  }
  return text
}

export function renderReport(id, { decision, factors, candidates }) {
  const caveats = ["bảng tỉ lệ shop trong rules.js chưa xác minh cho Set 18"]
  const xp = candidates.find(candidate => candidate.action === "xp")
  const roll = candidates.find(candidate => candidate.action === "roll")
  assert.ok(xp && roll, "expected full Rust trace")
  assert.ok(["buy", "hold"].includes(decision.action))
  const text = decision.action === "buy"
    ? describeBuy(decision, candidates, roll, caveats)
    : describeHold(candidates, xp, roll)
  const body = {
    action: decision.action,
    text: `${text} (${caveats.join("; ")})`,
    factors: orderFields(factors, factorFields),
    caveats,
    candidates: candidates.map(c => orderFields(c, traceFields[c.action])),
  }
  return { jsonrpc: "2.0", id, result: { content: [{ type: "text", text: JSON.stringify(body, null, 2) }] } }
}
