import { readFileSync } from "node:fs"
import { once } from "node:events"
import { replayHudEvidence } from "../src/ingest/hudEvidence.js"
import { observationTimeline } from "../src/ingest/observationTimeline.js"

try {
  const [format, path, age, alignment, ...rest] = process.argv.slice(2)
  if (!["jsonl", "hud-evidence"].includes(format) || !path || !/^\d+$/.test(age ?? "") ||
      rest.length || (alignment !== undefined && alignment !== "--aligned-match-clock")) {
    throw new Error("Usage: node scripts/replay-observation-timeline.js jsonl|hud-evidence INPUT MAX_AGE_MS [--aligned-match-clock]")
  }
  const records = format === "hud-evidence" ? replayHudEvidence(path).frames :
    readFileSync(path, "utf8").split(/\r?\n/).filter(line => line.trim()).map(line => JSON.parse(line))
  for (const state of observationTimeline(records, {maxAgeMs: Number(age), alignedMatchClock: Boolean(alignment)})) {
    if (!process.stdout.write(JSON.stringify(state) + "\n")) await once(process.stdout, "drain")
  }
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
