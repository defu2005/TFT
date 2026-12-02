import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import path from "node:path"
import os from "node:os"
import { ramSource } from "./ramSource.js"
import { createCoach } from "../core/coach.js"

test("ramSource returns missing file error when state file does not exist", async () => {
  const fakePath = path.join(os.tmpdir(), `nonexistent-tft-${Date.now()}.json`)
  const src = ramSource(fakePath)
  const state = await src.read()

  assert.equal(src.kind, "ram")
  assert.equal(state.gold, null)
  assert.equal(state.level, null)
  assert.equal(state.hp, null)
  assert.equal(state.stage, null)
  assert.ok(state.missing.includes("ram-state-file-not-found"))
})

test("ramSource keeps unreadable fields null and reports the probe error", async () => {
  const tmpPath = path.join(os.tmpdir(), `ram-test-null-${Date.now()}.json`)
  fs.writeFileSync(tmpPath, JSON.stringify({ ts: Date.now(), gold: 12, hp: null, level: null, stage: null, shop: null, error: "offsets-stale" }), "utf8")

  const state = await ramSource(tmpPath).read()

  assert.equal(state.gold, 12)
  assert.equal(state.hp, null)
  assert.equal(state.level, null)
  assert.equal(state.stage, null)
  assert.ok(state.missing.includes("hp"))
  assert.ok(state.missing.includes("ram-offsets-stale"))

  fs.unlinkSync(tmpPath)
})

test("ramSource correctly parses live RAM state file", async () => {
  const tmpPath = path.join(os.tmpdir(), `ram-test-${Date.now()}.json`)
  const sampleState = {
    ts: Date.now(),
    gold: 48,
    hp: 82,
    level: 7,
    stage: 3,
    shop: [
      { id: "TFT17_Ahri", cost: 4, copiesOwned: 1, priority: 0 },
      null,
      null,
      null,
      null
    ]
  }
  fs.writeFileSync(tmpPath, JSON.stringify(sampleState), "utf8")

  const src = ramSource(tmpPath)
  const state = await src.read()

  assert.equal(state.gold, 48)
  assert.equal(state.hp, 82)
  assert.equal(state.level, 7)
  assert.equal(state.stage, 3)
  assert.equal(state.shop[0].id, "TFT17_Ahri")
  assert.equal(state.missing.length, 0)

  fs.unlinkSync(tmpPath)
})

test("ramSource ignores the per-field reasons key written by the probe", async () => {
  const tmpPath = path.join(os.tmpdir(), `ram-reasons-${Date.now()}.json`)
  fs.writeFileSync(tmpPath, JSON.stringify({ ts: Date.now(), gold: 48, reasons: { gold: null, hp: "unconfirmed" } }), "utf8")

  const state = await ramSource(tmpPath).read()

  assert.equal(state.gold, 48)
  assert.equal("reasons" in state, false)
  fs.unlinkSync(tmpPath)
})

test("ramSource flags a stale or untimed RAM state file", async () => {
  const tmpPath = path.join(os.tmpdir(), `ram-test-stale-${Date.now()}.json`)
  // ts theo giây (như probe-ram.py) nhưng đã cũ hơn 5 giây
  fs.writeFileSync(tmpPath, JSON.stringify({ ts: Date.now() / 1000 - 60, gold: 10, hp: 90, level: 6, stage: 2, shop: null }), "utf8")
  const stale = await ramSource(tmpPath).read()
  assert.ok(stale.missing.includes("ram-state-stale"))
  assert.equal(stale.gold, null)
  assert.equal(stale.level, null)
  assert.equal(stale.hp, null)
  assert.equal(stale.stage, null)

  // thiếu ts hoàn toàn: coi là cũ
  fs.writeFileSync(tmpPath, JSON.stringify({ gold: 10, hp: 90, level: 6, stage: 2, shop: null }), "utf8")
  const untimed = await ramSource(tmpPath).read()
  assert.ok(untimed.missing.includes("ram-state-stale"))
  assert.equal(untimed.gold, null)

  // coach không mua/roll dựa trên số vàng cũ
  fs.writeFileSync(tmpPath, JSON.stringify({ ts: Date.now() / 1000 - 60, gold: 50, hp: 90, level: 6, stage: 2, shop: null }), "utf8")
  const record = await createCoach({ source: ramSource(tmpPath) }).tick()
  assert.equal(record.state.hudGoldUnknown, true)
  assert.equal(record.decision.action, "hold")

  // ts theo giây nhưng còn mới: không báo cũ
  fs.writeFileSync(tmpPath, JSON.stringify({ ts: Date.now() / 1000, gold: 10, hp: 90, level: 6, stage: 2, shop: null }), "utf8")
  const fresh = await ramSource(tmpPath).read()
  assert.ok(!fresh.missing.includes("ram-state-stale"))

  fs.unlinkSync(tmpPath)
})

test("ramSource treats non-finite or non-numeric fields as unknown, not 0 or 1", async () => {
  const tmpPath = path.join(os.tmpdir(), `ram-test-type-${Date.now()}.json`)
  fs.writeFileSync(tmpPath, JSON.stringify({ ts: Date.now() / 1000, gold: "abc", hp: "", level: true, stage: [], shop: null }), "utf8")
  const state = await ramSource(tmpPath).read()
  assert.equal(state.gold, null)
  assert.equal(state.hp, null)
  assert.equal(state.level, null)
  assert.equal(state.stage, null)
  assert.ok(state.missing.includes("gold"))
  fs.unlinkSync(tmpPath)
})

test("ramSource flags a timestamp far in the future as stale", async () => {
  const tmpPath = path.join(os.tmpdir(), `ram-test-future-${Date.now()}.json`)
  // ts bị ghi nhầm đơn vị (micro giây) sẽ nằm rất xa trong tương lai
  fs.writeFileSync(tmpPath, JSON.stringify({ ts: Date.now() * 1000, gold: 10, hp: 90, level: 6, stage: 2, shop: null }), "utf8")
  const state = await ramSource(tmpPath).read()
  assert.ok(state.missing.includes("ram-state-stale"))
  assert.equal(state.gold, null)
  fs.unlinkSync(tmpPath)
})

test("ramSource reports ram-no-offsets and keeps every field null", async () => {
  const tmpPath = path.join(os.tmpdir(), `ram-test-noffs-${Date.now()}.json`)
  fs.writeFileSync(tmpPath, JSON.stringify({ ts: Date.now() / 1000, pid: 1, gold: null, hp: null, level: null, stage: null, shop: null, error: "no-offsets" }), "utf8")
  const state = await ramSource(tmpPath).read()
  assert.ok(state.missing.includes("ram-no-offsets"))
  assert.equal(state.gold, null)
  assert.equal(state.hp, null)
  fs.unlinkSync(tmpPath)
})

test("a missing RAM file makes the coach say gold and level are unknown, not default", async () => {
  const fakePath = path.join(os.tmpdir(), `nonexistent-tft-cap-${Date.now()}.json`)
  const record = await createCoach({ source: ramSource(fakePath) }).tick()
  assert.equal(record.state.hudGoldUnknown, true)
  assert.equal(record.state.hudLevelUnknown, true)
  assert.match(record.reason.text, /vàng chưa biết nên không mua, roll hay xp; cấp chưa biết nên không roll hay xp/)
  assert.equal(record.decision.action, "hold")
  assert.doesNotMatch(record.reason.text, /mặc định cho ram-/)
})
