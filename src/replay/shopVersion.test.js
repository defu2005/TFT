import assert from "node:assert/strict"
import test from "node:test"
import { ShopVersionGate } from "./shopVersion.js"

test("drops OCR captured before a shop change when it returns after detection", () => {
  const gate = new ShopVersionGate()
  const active = { frame: 60, shopVersion: 0 }
  gate.activate(active)
  const capturedPts = 1000
  const ocrStartedVersion = gate.versionAt(capturedPts)
  assert.equal(gate.observe({ shopVersion: 1, pts: 1017 }), active)
  assert.equal(gate.active, null)
  const ocrResultReturnsAtPts = 1083
  assert.equal(ocrResultReturnsAtPts > 1017, true)
  assert.equal(ocrStartedVersion, 0)
  assert.equal(gate.accepts(capturedPts), false)
  assert.equal(gate.accepts(1050), true)
})
