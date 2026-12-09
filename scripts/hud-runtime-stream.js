/** Convert hud-reader.py JSON lines to the checkpoint's runtime observation format. */
import { createInterface } from "node:readline"
import { runtimeObservation } from "../src/replay/runtimeObservation.js"

for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
  if (!line.trim()) continue
  const hud = JSON.parse(line)
  if (hud.hudSchema !== 2 || !Number.isSafeInteger(hud.pts) || !Array.isArray(hud.timeBase)
      || !Number.isFinite(hud.mediaTimeMs) || (hud.source === "window" && !Number.isFinite(hud.captureStartedAtMs))) {
    throw Error("Expected a timed hud-reader.py sample")
  }
  console.log(JSON.stringify(runtimeObservation(hud, null)))
}
