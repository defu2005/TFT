import assert from "node:assert/strict"
import test from "node:test"
import { createLocalVisionSource } from "./localVisionSource.js"

function makeClient(resultOrError) {
  const calls = []
  return {
    calls,
    async readFrame(input) {
      calls.push(input)
      if (resultOrError instanceof Error) throw resultOrError
      return resultOrError
    },
    closed: 0,
    close() { this.closed += 1 },
  }
}

function bridgeResult(overrides = {}) {
  const frame = {
    gold: 0,
    level: 1,
    hp: 87,
    stage: "4-2",
    hudGoldUnknown: false,
    hudLevelUnknown: false,
    hudDetected: true,
    ...overrides,
  }
  return { ...frame, frame }
}

test("captures each read, passes frame and clock to bridge, and returns canonical state", async () => {
  const client = makeClient(bridgeResult())
  const captured = { imagePath: "round.png" }
  let captures = 0
  const source = createLocalVisionSource({
    client,
    captureFrame: async () => { captures += 1; return captured },
    evidenceKind: "real",
    clock: () => 1234,
  })

  const state = await source.read()

  assert.equal(captures, 1)
  assert.deepEqual(client.calls, [{ imagePath: "round.png", nowMs: 1234 }])
  assert.deepEqual(state, {
    gold: 0,
    level: 1,
    hp: 87,
    stage: 4,
    stageLabel: "4-2",
    shop: null,
    missing: ["shop"],
    shopUnknownSlots: [0, 1, 2, 3, 4],
    hudGoldUnknown: false,
    hudLevelUnknown: false,
    hudDetected: true,
    evidenceKind: "real",
    capturedAtMs: 1234,
    backend: "local-vision",
  })
})

test("preserves unknown gold and level as null rather than coercing them to zero", async () => {
  const client = makeClient(bridgeResult({ gold: null, level: null, hudGoldUnknown: true, hudLevelUnknown: true, hudDetected: false }))
  const source = createLocalVisionSource({ client, captureFrame: () => ({ imageBase64: "abc" }), clock: () => 7 })

  const state = await source.read()

  assert.equal(state.gold, null)
  assert.equal(state.level, null)
  assert.equal(state.stage, 4)
  assert.equal(state.stageLabel, "4-2")
  assert.equal(state.hudGoldUnknown, true)
  assert.equal(state.hudLevelUnknown, true)
})

test("missing bridge gold or level remains unknown", async () => {
  const client = makeClient({ hp: 50, stage: 3, hudDetected: true })
  const source = createLocalVisionSource({ client, captureFrame: () => ({ imagePath: "frame.png" }), clock: () => 10 })

  const state = await source.read()

  assert.equal(state.gold, null)
  assert.equal(state.level, null)
  assert.equal(state.stage, 3)
  assert.equal(state.stageLabel, null)
  assert.equal(state.hudGoldUnknown, true)
  assert.equal(state.hudLevelUnknown, true)
})

test("explicit null values remain unknown even if a nested frame contains stale values", async () => {
  const client = makeClient({
    gold: null,
    level: null,
    frame: { gold: 31, level: 5, hudDetected: true },
  })
  const source = createLocalVisionSource({ client, captureFrame: () => ({ imagePath: "frame.png" }), clock: () => 11 })

  const state = await source.read()

  assert.equal(state.gold, null)
  assert.equal(state.level, null)
  assert.equal(state.stage, null)
  assert.equal(state.stageLabel, null)
  assert.equal(state.hudGoldUnknown, true)
  assert.equal(state.hudLevelUnknown, true)
})

test("capture and bridge errors return structured abstention states without rejecting", async (t) => {
  for (const [name, options] of [
    ["capture", { captureFrame: async () => { throw new Error("capture failed") } }],
    ["bridge", { captureFrame: () => ({ imagePath: "frame.png" }), client: makeClient(new Error("bridge failed")) }],
  ]) {
    await t.test(name, async () => {
      const source = createLocalVisionSource({
        client: options.client ?? makeClient(bridgeResult()),
        captureFrame: options.captureFrame,
        evidenceKind: "synthetic",
        clock: () => 99,
      })
      const state = await source.read()
      assert.equal(state.gold, null)
      assert.equal(state.level, null)
      assert.equal(state.hudGoldUnknown, true)
      assert.equal(state.hudLevelUnknown, true)
      assert.equal(state.hudDetected, false)
      assert.equal(state.evidenceKind, "synthetic")
      assert.equal(state.capturedAtMs, 99)
      assert.equal(state.backend, "local-vision")
      assert.equal(state.abstained, true)
      assert.match(state.error.message, /failed/)
    })
  }
})

test("a failed read after a good read returns unknown fields instead of stale cached values", async () => {
  let fail = false
  const client = {
    async readFrame() {
      if (fail) throw new Error("temporary bridge failure")
      return bridgeResult({ gold: 22, level: 6 })
    },
    close() {},
  }
  const source = createLocalVisionSource({ client, captureFrame: () => ({ imagePath: "frame.png" }), clock: () => 40 })
  const first = await source.read()
  assert.equal(first.gold, 22)
  assert.equal(first.level, 6)
  fail = true
  const second = await source.read()

  assert.equal(second.gold, null)
  assert.equal(second.level, null)
  assert.equal(second.hp, null)
  assert.equal(second.stage, null)
  assert.equal(second.stageLabel, null)
  assert.equal(second.hudGoldUnknown, true)
  assert.equal(second.hudLevelUnknown, true)
  assert.equal(second.hudDetected, false)
  assert.equal(second.abstained, true)
  assert.match(second.error.message, /temporary bridge failure/)
})

test("uses frame capturedAtMs when supplied and close forwards to the client", async () => {
  const client = makeClient(bridgeResult({ capturedAtMs: 25 }))
  const source = createLocalVisionSource({ client, captureFrame: () => ({ imagePath: "frame.png" }), clock: () => 30 })
  const state = await source.read()

  assert.equal(state.capturedAtMs, 25)
  source.close()
  assert.equal(client.closed, 1)
})
