// Audit a JSONL of canonical observations. Does not read target processes or publish decisions.
import fs from "node:fs"
import { auditObservations } from "../src/ingest/observations.js"

try {
  if (process.argv.length !== 3) throw new Error("Usage: node scripts/audit-observations.js <observation.jsonl>")
  const lines = fs.readFileSync(process.argv[2], "utf8").split(/\r?\n/)
  const records = []
  for (let i = 0; i < lines.length; i++) {
    if (!lines[i].trim()) continue
    try { records.push(JSON.parse(lines[i])) }
    catch { throw new Error("Invalid JSON on line " + (i+1)) }
  }
  console.log(JSON.stringify(auditObservations(records), null, 2))
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
