import { replayHudEvidence, sealHudEvidence } from "../src/ingest/hudEvidence.js"

try {
  const [mode, path, flag, ...rest] = process.argv.slice(2)
  if (!path || !["seal", "replay"].includes(mode) || rest.length ||
      (flag !== undefined && (mode !== "replay" || flag !== "--report-only"))) {
    throw new Error("Usage: node scripts/replay-hud-evidence.js seal|replay INDEX.json [--report-only]")
  }
  const result = mode === "seal" ? sealHudEvidence(path) : replayHudEvidence(path)
  if (flag === "--report-only") {
    const { frames, ...report } = result
    console.log(JSON.stringify(report, null, 2))
  } else {
    console.log(JSON.stringify(result))
  }
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
