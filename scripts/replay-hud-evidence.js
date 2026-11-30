import { replayHudEvidence, sealHudEvidence } from "../src/ingest/hudEvidence.js"

try {
  const [mode, path, ...flags] = process.argv.slice(2)
  const usage = "Usage: node scripts/replay-hud-evidence.js seal|replay INDEX.json [--report-only] [--shop-knowledge HUD_CATALOG ROSTER]"
  if (!path || !["seal", "replay"].includes(mode) || (mode === "seal" && flags.length)) throw new Error(usage)
  const reportOnly = flags[0] === "--report-only"
  const options = reportOnly ? flags.slice(1) : flags
  let shopCatalogs
  if (options.length) {
    const [flag, hudCatalog, roster] = options
    if (flag !== "--shop-knowledge" || !hudCatalog || !roster || options.length !== 3) throw new Error(usage)
    shopCatalogs = {hudCatalog, roster}
  }
  const result = mode === "seal" ? sealHudEvidence(path) : replayHudEvidence(path, {shopCatalogs})
  if (reportOnly) {
    const { frames, ...report } = result
    console.log(JSON.stringify(report, null, 2))
  } else {
    console.log(JSON.stringify(result))
  }
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
