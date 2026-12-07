import assert from "node:assert/strict"
import test from "node:test"
import { createCoach } from "../core/coach.js"
import { localVisionSource } from "./sources.js"

function frameResult(frame) {
  return { ...frame, frame }
}

function makeClient(readFrame) {
  return { readFrame, close() {} }
}

test("local vision frame updates coach state with numeric stage", async () => {
  const source = localVisionSource({
    client: makeClient(async () => frameResult({
      gold: 60,
      level: 6,
      stage: "4-2",
      hudGoldUnknown: false,
      hudLevelUnknown: false,
      hudDetected: true,
    })),
    captureFrame: () => ({ imagePath: "frame.png" }),
    clock: () => 1234,
  })
  const coach = createCoach({ source })

  await coach.tick()

  const input = coach.getState().input
  assert.equal(input.gold, 60)
  assert.equal(input.level, 6)
  assert.equal(input.stage, 4)
  assert.equal(input.hudGoldUnknown, false)
  assert.equal(input.hudLevelUnknown, false)
})

test("blank local vision frame leaves gold and level unknown", async () => {
  const source = localVisionSource({
    client: makeClient(async () => frameResult({
      gold: null,
      level: null,
      stage: null,
      hudGoldUnknown: true,
      hudLevelUnknown: true,
      hudDetected: false,
    })),
    captureFrame: () => ({ imagePath: "blank.png" }),
    clock: () => 1235,
  })
  const coach = createCoach({ source })

  await coach.tick()

  const input = coach.getState().input
  assert.equal(input.gold, null)
  assert.equal(input.level, null)
  assert.equal(input.hudGoldUnknown, true)
  assert.equal(input.hudLevelUnknown, true)
  assert.equal(coach.getState().decision.action, "hold")
})

test("bridge failure after a good read abstains instead of deciding on stale values", async () => {
  let failed = false
  const source = localVisionSource({
    client: makeClient(async () => {
      if (failed) throw new Error("bridge disconnected")
      return frameResult({
        gold: 100,
        level: 4,
        stage: "4-2",
        hudGoldUnknown: false,
        hudLevelUnknown: false,
        hudDetected: true,
      })
    }),
    captureFrame: () => ({ imagePath: "frame.png" }),
    clock: () => 1236,
  })
  const coach = createCoach({ source })

  const goodRead = await coach.tick()
  assert.equal(goodRead.decision.action, "xp")
  failed = true
  const failedRead = await coach.tick()
  const state = coach.getState()

  assert.equal(failedRead.state.gold, null)
  assert.equal(failedRead.state.level, null)
  assert.equal(failedRead.state.hudGoldUnknown, true)
  assert.equal(failedRead.state.hudLevelUnknown, true)
  assert.equal(failedRead.state.abstained, true)
  assert.ok(!["xp", "roll"].includes(state.decision.action))
})
