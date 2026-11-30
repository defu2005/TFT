import { createHash } from "node:crypto"
import { lstatSync, readFileSync } from "node:fs"
import { replayOfflineDecisions } from "../src/ingest/offlineDecisionReplay.js"

function load(path, jsonl = false) {
  const info = lstatSync(path)
  if (!info.isFile() || info.size > 64 * 1024 * 1024) throw new Error("Expected a local file of at most 64 MiB")
  const bytes = readFileSync(path)
  if (bytes.length !== info.size) throw new Error("Input file changed while reading")
  const text = bytes.toString("utf8")
  const value = jsonl ? text.split(/\r?\n/).filter(line => line.trim()).map(line => JSON.parse(line)) : JSON.parse(text)
  return {value, sha256: createHash("sha256").update(bytes).digest("hex")}
}

try {
  const [timelinePath, ...flags] = process.argv.slice(2)
  const usage = "Usage: node scripts/replay-offline-decisions.js TIMELINE.jsonl [--knowledge BUNDLE.json] [--context CONTEXT.json]"
  if (!timelinePath || flags.length % 2) throw new Error(usage)
  const files = {}
  for (let index = 0; index < flags.length; index += 2) {
    const flag = flags[index]
    if (!["--knowledge", "--context"].includes(flag) || Object.hasOwn(files, flag)) throw new Error(usage)
    files[flag] = load(flags[index + 1])
  }
  const timeline = load(timelinePath, true)
  const result = replayOfflineDecisions(timeline.value, {
    knowledge: files["--knowledge"]?.value, context: files["--context"]?.value,
  })
  console.log(JSON.stringify({...result, inputs: {timeline: timeline.sha256,
    knowledge: files["--knowledge"]?.sha256 ?? null, context: files["--context"]?.sha256 ?? null}}, null, 2))
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
