import { readFile } from "node:fs/promises"
import { parseArgs } from "node:util"
import { adaptBuyFixture } from "../src/replay/buyFixtureAdapter.js"

async function main() {
  const { values } = parseArgs({ options: { fixture: { type: "string" } } })
  if (!values.fixture) throw Error("usage: node scripts/adapt-set19-buy-fixture.js --fixture EVENTS.jsonl")
  const text = await readFile(values.fixture, "utf8")
  const rows = text.split(/\r?\n/).flatMap((line, index) => {
    if (!line.trim()) return []
    try {
      return [JSON.parse(line)]
    } catch (error) {
      throw Error(`line ${index + 1}: invalid JSON`, { cause: error })
    }
  })
  for (const row of adaptBuyFixture(rows)) process.stdout.write(JSON.stringify(row) + "\n")
}

main().catch(error => {
  console.error(`Set 19 BUY fixture: ${error.message}`)
  process.exitCode = 1
})
