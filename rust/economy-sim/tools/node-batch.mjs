import { readFileSync, writeFileSync } from "node:fs"
import { performance } from "node:perf_hooks"
import { PROFILE, batchDocument, runRows } from "./kernel-ref.mjs"

const usage = "usage: node rust/economy-sim/tools/node-batch.mjs batch [--seed N] [--from N] [--to N] [--scenarios N] [--trials N] [--reserve N] [--scenario-reserve N] [--threads 1] [--output PATH]"

function fail(message) {
  console.error(message)
  process.exitCode = 1
}

function parseUInt(text, name, min, max) {
  if (!/^\d+$/.test(text)) throw Error(`invalid ${name}: expected an integer`)
  const value = Number(text)
  if (!Number.isSafeInteger(value) || value < min || value > max) {
    throw Error(`invalid ${name}: expected an integer in [${min}, ${max}]`)
  }
  return value
}

function take(args, index, name) {
  const value = args[index + 1]
  if (value === undefined) throw Error(`missing value for ${name}`)
  return value
}

function maxRssKb() {
  try {
    const text = readFileSync("/proc/self/status", "utf8")
    const line = text.split("\n").find(item => item.startsWith("VmHWM:"))
    if (!line) return "na"
    const kb = line.trim().split(/\s+/)[1]
    return /^\d+$/.test(kb) ? kb : "na"
  } catch {
    return "na"
  }
}

function main() {
  const args = process.argv.slice(2)
  const command = args[0]
  if (command !== "batch") throw Error(usage)
  let seed = 20261201
  let from = 0
  let to = null
  let scenarios = null
  let trials = 16
  let reserve = 30
  let scenarioReserve = null
  let output = null
  for (let index = 1; index < args.length; index++) {
    const arg = args[index]
    if (arg === "--seed") seed = parseUInt(take(args, index, arg), "seed", 0, 0xffffffff)
    else if (arg === "--from") from = parseUInt(take(args, index, arg), "from", 0, 10_000_000)
    else if (arg === "--to") to = parseUInt(take(args, index, arg), "to", 1, 10_000_000)
    else if (arg === "--scenarios") scenarios = parseUInt(take(args, index, arg), "scenarios", 1, 10_000_000)
    else if (arg === "--trials") trials = parseUInt(take(args, index, arg), "trials", 1, 100_000)
    else if (arg === "--threads") parseUInt(take(args, index, arg), "threads", 1, 1)
    else if (arg === "--reserve") reserve = parseUInt(take(args, index, arg), "reserve", 0, 60)
    else if (arg === "--scenario-reserve") scenarioReserve = parseUInt(take(args, index, arg), "scenario reserve", 0, 60)
    else if (arg === "--output") output = take(args, index, arg)
    else throw Error(`unexpected option: ${arg}`)
    index++
  }
  scenarioReserve = scenarioReserve ?? reserve
  if (scenarioReserve < reserve || scenarioReserve > 60) {
    throw Error(`invalid scenario reserve: expected an integer in [${reserve}, 60]`)
  }
  if (to !== null && scenarios !== null) throw Error("pass only one of --to and --scenarios")
  to = to ?? from + (scenarios ?? 1000)
  if (to <= from || to > 10_000_000) {
    throw Error(`invalid id range: expected 0 <= from < to <= 10000000, got ${from}..${to}`)
  }
  const profile = { ...PROFILE, reserve, scenarioReserve }
  const started = performance.now()
  const rows = runRows(seed, from, to, trials, profile)
  const kernelSec = (performance.now() - started) / 1000
  const document = batchDocument({ seed, from, to, trials, profile, rows })
  const text = `${JSON.stringify(document)}\n`
  if (output) writeFileSync(output, text)
  else process.stdout.write(text)
  const armSims = (to - from) * trials * 3
  console.error(`tft.economy-kernel.summary schema=tft.economy-kernel.v1 seed=${seed} from=${from} to=${to} trials=${trials} threads=1 arm_sims=${armSims} rows_sha256=${document.rowsSha256} kernel_sec=${kernelSec.toFixed(9)} max_rss_kb=${maxRssKb()}`)
}

try {
  main()
} catch (error) {
  fail(error.message)
}
