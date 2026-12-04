import { createHash } from "node:crypto"
import { createReadStream } from "node:fs"
import { readFile } from "node:fs/promises"
import { parseArgs } from "node:util"
import { parseSimulatorReplay, scoreSimulatorReplay } from "../src/replay/simulatorReplay.js"

async function main() {
  const { values } = parseArgs({ options: { log: { type: "string" }, clip: { type: "string" } } })
  if (!values.log) throw Error("usage: node scripts/score-set19-simulator.js --log RUN.jsonl [--clip RECORDING.mkv]")
  const entries = parseSimulatorReplay(await readFile(values.log, "utf8"))
  const verdicts = scoreSimulatorReplay(entries)
  const session = entries[0].row
  if (session.source === "windows_recording") {
    if (!values.clip) throw Error("--clip is required for windows_recording")
    const hash = createHash("sha256")
    for await (const chunk of createReadStream(values.clip)) hash.update(chunk)
    if (hash.digest("hex") !== session.clipSha256) throw Error("clip SHA-256 does not match the log")
  } else if (values.clip) {
    throw Error("--clip is reserved for windows_recording bundles")
  }
  for (const verdict of verdicts) process.stdout.write(JSON.stringify(verdict) + "\n")
}

main().catch(error => {
  console.error(`Set 19 simulator replay: ${error.message}`)
  process.exitCode = 1
})
