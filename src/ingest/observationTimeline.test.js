import assert from "node:assert/strict"
import test from "node:test"
import { observationTimeline } from "./observationTimeline.js"

const absent = {status: "unknown", value: null}
const observed = value => ({status: "observed", value})

function frame(streamId, sequence, timeMs, fields, extra = {}) {
  return {
    schema: "tft.observation.v1", matchId: "match-a", label: "synthetic",
    set: null, patch: null, timeBasis: "match", sequence, timeMs,
    source: {streamId, kind: "fixture", version: "test", evidenceId: streamId + "." + sequence},
    fields: {gold: absent, level: absent, hp: absent, stage: absent, shop: absent, ...fields},
    ...extra,
  }
}

test("expires an observed zero without filling a withdrawn field or leaking future patch metadata", () => {
  const frames = [
    frame("camera", 0, 0, {gold: observed(0), xp: observed({current: 0, needed: 2})}),
    frame("camera", 1, 100, {gold: absent}),
    frame("camera", 2, 500, {gold: observed(3)}, {set: "18", patch: "18.7"}),
  ]
  const states = [...observationTimeline(frames, {maxAgeMs: 200})]
  assert.deepEqual(states.map(state => state.timeMs), [0, 100, 201, 500])
  assert.deepEqual(states.map(state => state.fields.gold.status), ["observed", "unknown", "unknown", "observed"])
  assert.equal(states[0].fields.gold.value, 0)
  assert.equal(states[2].fields.xp.status, "stale")
  assert.equal(states[2].fields.xp.evidence[0].evidenceId, "camera.0")
  assert.equal(states[2].fields.xp.value, null)
  assert.equal(states[2].patch, null)
  assert.equal(states[3].patch, "18.7")
  assert.equal(states[3].readiness.legacyReplayReady, false)
})

test("combines simultaneous records deterministically and flags disagreements before they expire", () => {
  const first = frame("camera", 0, 0, {gold: observed(3)})
  const second = frame("labels", 0, 0, {gold: observed(7), hp: observed(100)})
  const third = frame("labels", 1, 100, {gold: absent, hp: observed(90)})
  const options = {maxAgeMs: 150, alignedMatchClock: true}
  const states = [...observationTimeline([second, first, third], options)]
  assert.deepEqual(states, [...observationTimeline([first, second, third], options)])
  assert.deepEqual(states[0].fields.gold.evidence.map(row => row.evidenceId), ["camera.0", "labels.0"])
  assert.equal(states[0].fields.gold.status, "conflict")
  assert.equal(states[0].fields.gold.value, null)
  assert.equal(states[1].fields.gold.value, 3)
  assert.equal(states[1].fields.hp.value, 90)
  assert.throws(() => [...observationTimeline([first, second], {maxAgeMs: 150})], /aligned match clock/)
  assert.throws(() => [...observationTimeline([first, {...second, timeBasis: "utc"}], options)], /one clock basis/)
  assert.throws(() => [...observationTimeline([first, {...second, matchId: "match-b"}], options)], /one match/)
  assert.throws(() => [...observationTimeline([first, second], {maxAgeMs: -1})], /maxAgeMs/)
})

test("keeps unknown shop slots and estimated HP out of readiness and disallows mixed labels", () => {
  const shop = Array.from({length: 5}, () => ({kind: "empty"}))
  shop[2] = {kind: "unknown"}
  const input = frame("camera", 0, 0, {
    gold: observed(2), level: observed(1), hp: {status: "estimated", value: 80},
    stage: observed(1), shop: observed(shop),
  }, {set: "18", patch: "18.7"})
  const [partial] = observationTimeline([input], {maxAgeMs: 0})
  assert.equal(partial.fields.shop.value[0].kind, "empty")
  assert.equal(partial.fields.shop.value[2].kind, "unknown")
  assert.deepEqual(partial.readiness.missing, ["hp", "shop[2]"])
  const real = frame("manual", 0, 10, {}, {label: "real",
    source: {streamId: "manual", kind: "manual", version: "test", evidenceId: "manual.0"}})
  assert.throws(() => [...observationTimeline([input, real], {maxAgeMs: 10, alignedMatchClock: true})], /mixed labels/)
})
