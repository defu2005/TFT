import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import { join } from "node:path"
import { parseArgs } from "node:util"
import { evaluateDataset } from "../src/model/offlineRanker.js"

const USAGE = "node scripts/evaluate-offline-ranker.js --dataset DIR [--config FILE] [--iterations 1000]"
const DEFAULT_CONFIG = new URL("../src/data/fixtures/set19-live-xp/hud-config.json", import.meta.url)

try {
  const { values } = parseArgs({ options: {
    dataset: { type: "string" }, config: { type: "string" }, iterations: { type: "string", default: "1000" },
    help: { type: "boolean" },
  } })
  if (values.help) process.stdout.write(`${USAGE}\n`)
  else {
    if (!values.dataset) throw Error("--dataset is required")
    if (!/^\d+$/.test(values.iterations)) throw Error("--iterations must be a non-negative safe integer")
    const read = file => readFileSync(file, "utf8")
    const digest = content => createHash("sha256").update(content).digest("hex")
    const config = read(values.config ?? DEFAULT_CONFIG)
    const datasetSha256 = {}
    const rows = []
    for (const split of ["train", "validation", "test", "synthetic"]) {
      const file = join(values.dataset, `${split}.jsonl`)
      const input = read(file)
      datasetSha256[`${split}.jsonl`] = digest(input)
      for (const [line, text] of input.split(/\r?\n/).entries()) {
        if (!text.trim()) continue
        try {
          const row = JSON.parse(text)
          if (row?.split !== split) throw Error(`expected split ${split}`)
          rows.push(row)
        } catch (error) {
          throw Error(`${file}:${line + 1}: ${error.message}`)
        }
      }
    }
    const report = evaluateDataset(rows, JSON.parse(config), { iterations: Number(values.iterations) })
    process.stdout.write(`${JSON.stringify({ configSha256: digest(config), datasetSha256, ...report }, null, 2)}\n`)
  }
} catch (error) {
  process.stderr.write(`${error.message}\n${USAGE}\n`)
  process.exitCode = 1
}
