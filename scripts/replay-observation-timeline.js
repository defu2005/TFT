import { readFileSync } from "node:fs"
import { once } from "node:events"
import { readAlignedHudArchive } from "../src/ingest/alignedHudArchive.js"
import { replayHudEvidence } from "../src/ingest/hudEvidence.js"
import { observationTimeline } from "../src/ingest/observationTimeline.js"

try {
  const [format, path, age, alignment, ...rest] = process.argv.slice(2)
  if (!["jsonl", "hud-evidence", "hud-archive-alignment"].includes(format) || !path || !/^\d+$/.test(age ?? "") ||
      rest.length || (alignment !== undefined && (format !== "jsonl" || alignment !== "--aligned-match-clock"))) {
    throw new Error("Usage: node scripts/replay-observation-timeline.js jsonl|hud-evidence|hud-archive-alignment INPUT MAX_AGE_MS [--aligned-match-clock]")
  }
  let records
  if (format === "hud-archive-alignment") records = readAlignedHudArchive(path).records
  else if (format === "hud-evidence") records = replayHudEvidence(path).frames
  else records = readFileSync(path, "utf8").split(/\r?\n/).filter(line => line.trim()).map(line => JSON.parse(line))
  const alignedMatchClock = format === "hud-archive-alignment" || Boolean(alignment)
  for (const state of observationTimeline(records, {maxAgeMs: Number(age), alignedMatchClock})) {
    if (!process.stdout.write(JSON.stringify(state) + "\n")) await once(process.stdout, "drain")
  }
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
