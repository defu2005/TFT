import fs from "node:fs/promises"
import { parseArgs } from "node:util"
import { replayRealtime } from "../src/replay/realtimeReplay.js"
import { evaluateReplay } from "../src/replay/evaluate.js"

const load = async path => JSON.parse(await fs.readFile(path, "utf8"))

async function main() {
  const { values } = parseArgs({ options: {
    demo: { type: "boolean" },
    input: { type: "string" },
    config: { type: "string" },
    speed: { type: "string", default: "1" },
    "max-age-ms": { type: "string", default: "250" },
    "level-up-reserve-gold": { type: "string" },
    summary: { type: "boolean" },
  } })
  const { demo, input, config } = values
  if (demo ? input || config : !input || !config) {
    throw Error("usage: node scripts/replay-set19-realtime.js --demo | --input INPUT.json --config CONFIG.json [--speed 1] [--max-age-ms 250] [--level-up-reserve-gold GOLD] [--summary]")
  }
  const fixture = demo
    ? await load(new URL("../src/data/fixtures/set19-replay.demo.json", import.meta.url))
    : { input: await load(input), config: await load(config) }
  const levelUpReserveGold = values["level-up-reserve-gold"]
  if (levelUpReserveGold !== undefined) {
    if (!/^\d+$/.test(levelUpReserveGold)) throw Error("--level-up-reserve-gold must be a non-negative integer")
    fixture.config.levelUpReserveGold = Number(levelUpReserveGold)
  }
  const options = {
    speed: Number(values.speed), maxAgeMs: Number(values["max-age-ms"]),
  }
  if (values.summary) {
    const summary = await evaluateReplay(fixture.input, fixture.config, options)
    process.stdout.write(JSON.stringify(summary, null, 2) + "\n")
    return
  }
  await replayRealtime(fixture.input, fixture.config, event => process.stdout.write(JSON.stringify(event) + "\n"), options)
}

main().catch(error => {
  console.error(error.message)
  process.exitCode = 1
})
