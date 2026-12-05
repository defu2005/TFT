// Payload cũ của lát nền: ví dụ v1 không có reroll_price, cùng blob với
// codex/compute-queue tại c80d2fd. Schema lát này thêm reroll_price tùy chọn.
// item_inventory, augment_offer và augment_slot chỉ có trên oracle 64af371,
// thuộc lát sau, nên chưa có trong hợp đồng này.
import assert from "node:assert/strict"
import fs from "node:fs"
import test from "node:test"
import { decide, HOLD } from "../engine/decide.js"
import { replayRealtime } from "./realtimeReplay.js"

const read = path => JSON.parse(fs.readFileSync(new URL(path, import.meta.url)))
const schema = read("../../schemas/tft.vod.input.v1.schema.json")
const example = read("../data/fixtures/vod-input-v1.example.json")
const selfSchema = schema.$defs.state.properties.self

test("the v1 example stays valid without reroll_price or later oracle fields", () => {
  assert.equal(example.schema_version, "tft.vod.input.v1")
  assert.equal(example.data_kind, "synthetic")
  for (const snapshot of example.snapshots) {
    assert.equal(Object.hasOwn(snapshot.self, "reroll_price"), false)
    assert.equal(Object.hasOwn(snapshot.self, "item_inventory"), false)
    assert.equal(Object.hasOwn(snapshot.self, "augment_offer"), false)
    for (const key of Object.keys(snapshot.self)) {
      assert.equal(Object.hasOwn(selfSchema.properties, key), true, key)
    }
  }
  for (const event of example.events) {
    for (const key of Object.keys(event.details ?? {})) {
      assert.equal(Object.hasOwn(schema.$defs.event.properties.details.properties, key), true, key)
      assert.notEqual(key, "augment_slot")
    }
  }
  assert.equal(Object.hasOwn(selfSchema.properties, "reroll_price"), true)
  assert.equal(selfSchema.required.includes("reroll_price"), false)
  assert.equal(selfSchema.additionalProperties, false)
  assert.equal(Object.hasOwn(schema.$defs, "item_inventory"), false)
  assert.equal(Object.hasOwn(selfSchema.properties, "item_inventory"), false)
  assert.equal(Object.hasOwn(selfSchema.properties, "augment_offer"), false)
  assert.equal(Object.hasOwn(schema.$defs.event.properties.details.properties, "augment_slot"), false)
})

test("replay accepts the example payload and an omitted XP budget keeps the old threshold", async () => {
  const output = []
  await replayRealtime(example, {
    set: "19", patch: "19.1", dataKind: "synthetic",
    profile: { set: "19", base: {
      maxCost: 5, poolCopies: [0, 30, 25, 18, 10, 9], champsPerCost: [0, 13, 13, 13, 12, 8],
      shopOdds: [null, ...Array.from({ length: 11 }, () => [1, 0, 0, 0, 0])],
    }, patches: [{ version: "19.1" }] },
  }, entry => output.push(entry), { speed: 0 })
  assert.equal(output[0].type, "abstain")
  assert.equal(output[0].reason, "patch_unconfirmed")

  const out = { action: 0, slot: -1, score: 0, hit: 0, bench: -1 }
  const trace = []
  decide({ level: 3, stage: 2, gold: 20, hp: 80, shop: [null, null, null, null, null], target: null }, out, trace)
  assert.equal(out.action, HOLD)
  assert.match(trace.find(candidate => candidate.action === "xp").note, /cần 50/)
})
