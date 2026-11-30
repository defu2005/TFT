import test from "node:test"
import assert from "node:assert/strict"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { validateObservation, assessObservation, auditObservations, observationToReplayState, observationReplaySource } from "./observations.js"
import { replaySource } from "./sources.js"

function observed(value){return {status:"observed",value}}
function sample(sequence=0){return {schema:"tft.observation.v1",matchId:"fixture-match",label:"synthetic",set:"18",patch:"18.7",timeBasis:"match",timeMs:sequence*250,sequence,source:{kind:"fixture",streamId:"fixture-stream",version:"test-v1",evidenceId:"sample-"+sequence},fields:{gold:observed(0),level:observed(7),hp:observed(0),stage:observed(3),shop:observed([{kind:"champion",id:"TEST_UNIT",cost:3,price:2},{kind:"empty"},{kind:"empty"},{kind:"empty"},{kind:"empty"}])}}}

test("known zero and observed price survive without fallback", () => {
  const state = observationToReplayState(sample())
  assert.equal(state.gold, 0)
  assert.equal(state.hp, 0)
  assert.equal(state.shop[0].price, 2)
  assert.equal(state.shop[1], null)
  assert.ok(state.missing.includes("board"))
})

test("unknown slot is not an empty slot", () => {
  const o = sample()
  o.fields.shop.value[1] = {kind:"unknown"}
  assert.deepEqual(assessObservation(o).missing, ["shop[1]"])
  assert.throws(() => observationToReplayState(o), /not ready/)
})

test("unknown/conflict cannot carry a guessed value", () => {
  for (const status of ["unknown", "conflict"]) {
    const o = sample()
    o.fields.gold = {status, value:0}
    assert.throws(() => validateObservation(o), /must be null/)
  }
})

test("estimated observations and unknown patch fail readiness, not schema", () => {
  const o = sample()
  o.fields.hp.status = "estimated"
  o.patch = null
  assert.deepEqual(assessObservation(o).missing, ["hp", "patch"])
})

test("unknown champion price and tier are not inferred", () => {
  const o = sample()
  o.fields.shop.value[0].price = null
  o.fields.shop.value[0].cost = null
  assert.deepEqual(assessObservation(o).missing, ["shop[0]"])
})

test("special offers can be valid evidence but cannot be silently mapped to empty", () => {
  const o = sample()
  o.fields.shop.value[0] = {kind:"offer", id:"OFFER", price:3}
  assert.equal(assessObservation(o).economyShapeReady, true)
  assert.equal(assessObservation(o).legacyReplayReady, false)
  assert.throws(() => observationToReplayState(o), /special offer/)
})

test("fixture cannot be labeled real and mixed labels cannot share a match", () => {
  const o = sample()
  o.label = "real"
  assert.throws(() => validateObservation(o), /fixture cannot be real/)
  o.source.kind = "screen"
  o.source.streamId = "screen1"
  assert.throws(() => auditObservations([sample(), o]), /mixed labels/)
})

test("rejects duplicate, reversed and conflicting patch observations", () => {
  assert.throws(() => auditObservations([sample(),sample()]), /non-monotonic/)
  assert.throws(() => auditObservations([sample(1),sample(0)]), /non-monotonic/)
  const o = sample(1)
  o.patch = "18.8"
  assert.throws(() => auditObservations([sample(),o]), /conflicting patch/)
})

test("audit separates real and synthetic, never reports accuracy", () => {
  const o = sample()
  o.label = "real"
  o.matchId = "different-pseudonym"
  o.source.kind = "screen"
  const a = auditObservations([sample(),sample(1),o])
  assert.equal(a.groups.synthetic.records,2)
  assert.equal(a.groups.real.records,1)
  assert.equal(a.accuracy,null)
})

test("canonical replay is finite and retains provenance", async () => {
  const src = observationReplaySource({schema:"tft.observation.replay.v1",frames:[sample(),sample(1)]})
  assert.equal((await src.read()).observation.sequence,0)
  assert.equal((await src.read()).observation.sequence,1)
  await assert.rejects(src.read(), /end of observation replay/)
})

test("existing replay entry point accepts opt-in schema and preserves legacy looping", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),"tft-observation-test-"))
  try {
    const p = path.join(dir,"replay.json")
    fs.writeFileSync(p, JSON.stringify({schema:"tft.observation.replay.v1",frames:[sample()]}))
    const canonical = replaySource(p)
    assert.equal((await canonical.read()).hp,0)
    await assert.rejects(canonical.read(), /end of observation replay/)
    fs.writeFileSync(p, JSON.stringify({synthetic:true,frames:[{gold:5}]}))
    const old = replaySource(p)
    assert.equal((await old.read()).gold,5)
    assert.equal((await old.read()).gold,5)
  } finally { fs.rmSync(dir,{recursive:true,force:true}) }
})

test("media-clock records preserve stale and unsupported as null without reading them as observed", () => {
  const o = sample()
  o.timeBasis = "media"
  o.fields.gold = { status: "stale", value: null }
  o.fields.hp = { status: "unsupported", value: null }
  assert.deepEqual(assessObservation(o).missing, ["gold", "hp"])
  o.fields.hp.value = 0
  assert.throws(() => validateObservation(o), /unsupported must be null/)
})
