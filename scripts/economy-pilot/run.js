import { createHash, randomUUID } from "node:crypto"
import fs from "node:fs"
import path from "node:path"
import { parseArgs } from "node:util"
import { isMainThread, Worker, workerData } from "node:worker_threads"
import { ARMS, PROFILE, runScenario } from "./simulation.js"

const SCHEMA = "tft.economy-pilot.v1"
const OPTIONS = {
  scenarios: { type: "string", default: "1000" },
  trials: { type: "string", default: "16" },
  "shard-size": { type: "string", default: "25" },
  seed: { type: "string", default: "20261201" },
  reserve: { type: "string", default: "30" },
  "scenario-reserve": { type: "string" },
  workers: { type: "string", default: "1" },
  from: { type: "string", default: "0" },
  to: { type: "string" },
}
const SOURCE_FILES = ["./run.js", "./simulation.js", "../../src/data/profile.js",
  "../../src/data/rules.js", "../../src/engine/odds.js"]

const encode = value => JSON.stringify(value)
const sha256 = value => createHash("sha256").update(value).digest("hex")
const implementation = () => Object.fromEntries(SOURCE_FILES.map(relative => [
  relative, sha256(fs.readFileSync(new URL(relative, import.meta.url))),
]))
const readJson = file => JSON.parse(fs.readFileSync(file, "utf8"))

function count(text, name, min, max) {
  const value = Number(text)
  if (!/^\d+$/.test(String(text)) || !Number.isSafeInteger(value) || value < min || value > max) {
    throw Error(`invalid ${name}: expected an integer in [${min}, ${max}]`)
  }
  return value
}

// Link publishes the completed temporary file atomically and leaves the first
// publication in place if two workers finish the same deterministic task.
function publish(file, value) {
  const content = `${encode(value)}\n`
  const temporary = `${file}.${randomUUID()}.tmp`
  try {
    fs.writeFileSync(temporary, content, { flag: "wx" })
    try {
      fs.linkSync(temporary, file)
    } catch (error) {
      if (error.code !== "EEXIST") throw error
      if (fs.readFileSync(file, "utf8") !== content) throw Error(`conflicting existing file: ${file}`)
    }
  } finally {
    fs.rmSync(temporary, { force: true })
  }
}

function init(root, args) {
  const settings = {
    scenarios: count(args.scenarios, "scenarios", 1, 10_000_000),
    trials: count(args.trials, "trials", 1, 100_000),
    shardSize: count(args["shard-size"], "shard-size", 1, 10_000),
    seed: count(args.seed, "seed", 0, 0xffffffff),
  }
  const reserve = count(args.reserve, "reserve", 0, 60)
  const scenarioReserve = count(args["scenario-reserve"] ?? reserve, "scenario reserve", reserve, 60)
  fs.mkdirSync(path.join(root, "shards"), { recursive: true })
  publish(path.join(root, "manifest.json"), {
    schema: SCHEMA, ...settings, profile: { ...PROFILE, reserve, scenarioReserve }, implementation: implementation(),
  })
}

function loadRun(root) {
  const manifest = readJson(path.join(root, "manifest.json"))
  const reserve = count(manifest.profile.reserve, "reserve", 0, 60)
  const scenarioReserve = count(manifest.profile.scenarioReserve, "scenario reserve", reserve, 60)
  if (manifest.schema !== SCHEMA || encode(manifest.profile) !== encode({ ...PROFILE, reserve, scenarioReserve }) ||
      encode(manifest.implementation) !== encode(implementation())) {
    throw Error("manifest does not match this implementation or synthetic profile")
  }
  count(manifest.scenarios, "scenarios", 1, 10_000_000)
  count(manifest.trials, "trials", 1, 100_000)
  count(manifest.shardSize, "shard size", 1, 10_000)
  count(manifest.seed, "seed", 0, 0xffffffff)
  const fingerprint = sha256(encode(manifest))
  return { manifest, fingerprint, shards: Math.ceil(manifest.scenarios / manifest.shardSize) }
}

function shardSpec(root, config, index) {
  const { manifest, fingerprint } = config
  const start = index * manifest.shardSize
  const end = Math.min(start + manifest.shardSize, manifest.scenarios)
  const file = path.join(root, "shards", `${String(index).padStart(6, "0")}.json`)
  return { start, end, file, index, fingerprint }
}

function verifyShard(spec) {
  const shard = readJson(spec.file)
  const { start, end, index, fingerprint } = spec
  if (shard.fingerprint !== fingerprint || shard.index !== index || shard.start !== start || shard.end !== end ||
      !Array.isArray(shard.rows) || shard.rows.length !== end - start ||
      shard.sha256 !== sha256(encode(shard.rows)) ||
      shard.rows.some((row, offset) => row.scenario.id !== start + offset)) {
    throw Error(`invalid shard: ${spec.file}`)
  }
  return shard.rows
}

function runShards(root, from, to, stride) {
  const config = loadRun(root)
  const { seed, trials, profile } = config.manifest
  for (let index = from; index < to; index += stride) {
    const spec = shardSpec(root, config, index)
    if (fs.existsSync(spec.file)) {
      verifyShard(spec)
      continue
    }
    const { start, end, fingerprint } = spec
    const rows = Array.from({ length: end - start }, (_, offset) => runScenario(seed, start + offset, trials, profile))
    publish(spec.file, { fingerprint, index, start, end, sha256: sha256(encode(rows)), rows })
  }
}

function startWorker(data) {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL(import.meta.url), { workerData: data })
    worker.on("error", reject)
    worker.on("exit", code => code === 0 ? resolve() : reject(Error(`worker exited with code ${code}`)))
  })
}

function addMetrics(totals, row) {
  for (const arm of ARMS) {
    for (const key of Object.keys(row.arms[arm])) {
      totals.arms[arm][key] = (totals.arms[arm][key] ?? 0) + row.arms[arm][key]
    }
  }
  for (const [key, pair] of Object.entries(row.pairedHit)) {
    const target = totals.pairedHit[key] ??= { gain: 0, loss: 0 }
    target.gain += pair.gain
    target.loss += pair.loss
  }
  totals.scenarios++
}

function summarize(root, config, from, to) {
  const groups = new Map()
  for (let index = from; index < to; index++) {
    for (const row of verifyShard(shardSpec(root, config, index))) {
      const { poolPressure, targetTier, level, need } = row.scenario
      for (const key of ["all", `pool:${poolPressure}`, `tier:${targetTier}`, `level:${level}`, `need:${need}`]) {
        if (!groups.has(key)) groups.set(key, {
          scenarios: 0, arms: Object.fromEntries(ARMS.map(arm => [arm, {}])), pairedHit: {},
        })
        addMetrics(groups.get(key), row)
      }
    }
  }
  return Object.fromEntries(groups)
}

function report(root, config) {
  const { manifest, fingerprint, shards } = config
  const results = {}
  for (const [key, group] of Object.entries(summarize(root, config, 0, shards))) {
    const trialsPerArm = group.scenarios * manifest.trials
    const arms = Object.fromEntries(ARMS.map(arm => [
      arm, Object.fromEntries(Object.entries(group.arms[arm]).map(([metric, total]) => [metric, total / trialsPerArm])),
    ]))
    const pairedHit = Object.fromEntries(Object.entries(group.pairedHit).map(([comparison, counts]) => [
      comparison, { ...counts, difference: (counts.gain - counts.loss) / trialsPerArm },
    ]))
    results[key] = { scenarios: group.scenarios, trialsPerArm, arms, pairedHit }
  }
  return {
    schema: SCHEMA, fingerprint, source: manifest.profile.label,
    horizon: "one planning phase", trials: manifest.scenarios * manifest.trials * ARMS.length,
    shards, results,
  }
}

async function main() {
  const [command, directory, ...parameters] = process.argv.slice(2)
  if (!directory || !["init", "run", "report", "summarize"].includes(command)) {
    throw Error("usage: node scripts/economy-pilot/run.js init|run|report|summarize DIR [--scenarios N --trials N --shard-size N --seed N --reserve N --scenario-reserve N | --workers N --from I --to J]")
  }
  const { values: args } = parseArgs({ args: parameters, options: OPTIONS })
  const allowed = new Set({
    init: ["scenarios", "trials", "shard-size", "seed", "reserve", "scenario-reserve"], run: ["workers", "from", "to"],
    report: [], summarize: ["from", "to"],
  }[command])
  for (const argument of parameters.filter(value => value.startsWith("--"))) {
    if (!allowed.has(argument.slice(2).split("=")[0])) throw Error(`unexpected option for ${command}: ${argument}`)
  }
  const root = path.resolve(directory)
  if (command === "init") return init(root, args)
  const config = loadRun(root)
  if (command === "report") return console.log(JSON.stringify(report(root, config), null, 2))
  const { shards, fingerprint } = config
  const from = count(args.from, "from shard", 0, shards - 1)
  const to = count(args.to ?? shards, "to shard (exclusive)", from + 1, shards)
  if (command === "summarize") {
    const groups = summarize(root, config, from, to)
    return console.log(encode({ schema: "tft.economy-shard-summary.v1", fingerprint, from, to, groups }))
  }
  const workers = Math.min(count(args.workers, "workers", 1, 256), to - from)
  if (workers === 1) return runShards(root, from, to, 1)
  await Promise.all(Array.from({ length: workers }, (_, number) => startWorker({
    root, from: from + number, to, stride: workers,
  })))
}

if (isMainThread) {
  main().catch(error => {
    console.error(error.message)
    process.exitCode = 1
  })
} else {
  const { root, from, to, stride } = workerData
  runShards(root, from, to, stride)
}
