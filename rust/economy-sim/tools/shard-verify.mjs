// Compare the experimental Rust adapter to the original, pinned Node runner.
import assert from "node:assert/strict"
import { execFile, execFileSync, spawnSync } from "node:child_process"
import { createHash } from "node:crypto"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"

const ORACLE_SHA = "68631b5c1ad58e13abd9997e9094714ec6394b4f"
const MANIFEST = "tft.economy-rust-shard-manifest.v1"
const SUMMARY = "tft.economy-rust-shard-summary.v1"
const crate = fileURLToPath(new URL("..", import.meta.url))
const [oracleDir, binary] = process.argv.slice(2).map(arg => path.resolve(arg))
assert(oracleDir && binary, "usage: node tools/shard-verify.mjs QUEUE_ORACLE_DIR ECONOMY_SHARD_BIN")
const oracleFiles = [
  "scripts/economy-pilot/run.js", "scripts/economy-pilot/simulation.js",
  "src/data/profile.js", "src/data/rules.js", "src/engine/odds.js",
  "scripts/compute-queue/queue.py",
]
const git = (...args) => execFileSync("git", ["-C", oracleDir, ...args], { encoding: "utf8" })
assert.equal(git("rev-parse", "HEAD").trim(), ORACLE_SHA)
git("diff", "--exit-code", "HEAD", "--", ...oracleFiles)

const runner = path.join(oracleDir, oracleFiles[0])
const node = (...args) => execFileSync(process.execPath, [runner, ...args], { encoding: "utf8" })
const rust = (...args) => execFileSync(binary, args.map(String))
const read = file => JSON.parse(fs.readFileSync(file, "utf8"))
const write = (file, value) => fs.writeFileSync(file, JSON.stringify(value))
const hash = bytes => createHash("sha256").update(bytes).digest("hex")
const temporary = fs.mkdtempSync(path.join(os.tmpdir(), "economy-shard-verify-"))
const fixture = read(path.join(crate, "fixtures", "synthetic-shard-manifest.json"))
assert.equal(fixture.schema, MANIFEST)
const checked = []
const implementationFiles = [
  "Cargo.lock", "Cargo.toml", "src/bin/economy-shard.rs", "src/lib.rs",
  "src/profile.rs", "src/rng.rs", "src/sim.rs",
]

function rejectRust(manifest, from, to, output, message) {
  const result = spawnSync(binary, [manifest, String(from), String(to), output], { encoding: "utf8" })
  assert.equal(result.status, 1, result.error?.message)
  assert.match(result.stderr, message)
}

function compare(name, manifest, ranges) {
  const dir = path.join(temporary, name)
  fs.mkdirSync(dir)
  const manifestFile = path.join(dir, "rust-manifest.json")
  write(manifestFile, manifest)
  node("init", dir,
    "--seed", String(manifest.seed), "--scenarios", String(manifest.scenarios),
    "--trials", String(manifest.trials), "--shard-size", String(manifest.shardSize),
    "--reserve", String(manifest.profile.reserve), "--scenario-reserve", String(manifest.profile.scenarioReserve))
  const nodeManifestFile = path.join(dir, "manifest.json")
  const nodeManifest = read(nodeManifestFile)
  const { label, reserve, scenarioReserve } = nodeManifest.profile
  assert.deepEqual({ label, reserve, scenarioReserve }, manifest.profile)
  node("run", dir)

  let batchFingerprint
  for (const [from, to] of ranges) {
    const expected = JSON.parse(node("summarize", dir, "--from", String(from), "--to", String(to)))
    const output = path.join(dir, `rust-${from}-${to}.json`)
    const repeated = path.join(dir, `repeat-${from}-${to}.json`)
    rust(manifestFile, from, to, output)
    rust(manifestFile, from, to, repeated)
    const bytes = fs.readFileSync(output)
    assert.deepEqual(fs.readFileSync(repeated), bytes)
    const actual = JSON.parse(bytes)
    assert.equal(expected.schema, "tft.economy-shard-summary.v1")
    assert.equal(expected.fingerprint, hash(fs.readFileSync(nodeManifestFile, "utf8").trimEnd()))
    assert.equal(actual.schema, SUMMARY)
    assert.equal(actual.run.runner, "rust/economy-sim/economy-shard")
    assert.deepEqual(actual.run.manifest, manifest)
    assert.deepEqual(actual.run.sourceSha256, Object.fromEntries(implementationFiles.map(file =>
      [file, hash(fs.readFileSync(path.join(crate, file)))])))
    assert.equal(actual.fingerprint, hash(JSON.stringify(actual.run)))
    assert.notEqual(actual.fingerprint, expected.fingerprint)
    batchFingerprint ??= actual.fingerprint
    assert.equal(actual.fingerprint, batchFingerprint)
    assert.deepEqual({ from: actual.from, to: actual.to, groups: actual.groups },
      { from: expected.from, to: expected.to, groups: expected.groups })
    checked.push({ case: name, from, to, scenarios: actual.groups.all.scenarios, trials: manifest.trials })

    if (name === "reserve-sweep" && from === 0) {
      const expectedFile = path.join(dir, "node-summary.json")
      write(expectedFile, expected)
      // Exercise #33's actual validator against both documents. The Node
      // manifest and fingerprint are used only for the original Node summary.
      execFileSync("python3", ["-B", "-c", `
import hashlib, json, runpy, sys
script, manifest, node, rust = sys.argv[1:]
cls = runpy.run_path(script)["Queue"]
queue = cls.__new__(cls)
with open(manifest, "rb") as handle:
    data = handle.read()
queue.manifest = json.loads(data)
queue.fingerprint = hashlib.sha256(data.rstrip(b"\\n")).hexdigest()
with open(node) as handle:
    node_summary = json.load(handle)
with open(rust) as handle:
    rust_summary = json.load(handle)
job = {key: node_summary[key] for key in ("from", "to")}
queue.verify_summary(job, node_summary)
try:
    queue.verify_summary(job, rust_summary)
except ValueError as error:
    assert str(error) == "wrong summary run or shard range"
else:
    raise AssertionError("Node queue accepted the Rust contract")
`, path.join(oracleDir, oracleFiles[5]), nodeManifestFile, expectedFile, output])
    }
  }
  return batchFingerprint
}

try {
  const fingerprints = [
    compare("reserve-sweep", fixture, [[0, 12], [3, 4], [11, 12]]),
    compare("max-seed", {
      ...fixture, scenarios: 10, trials: 2, shardSize: 4, seed: 0xffffffff,
      profile: { ...fixture.profile, reserve: 0, scenarioReserve: 0 },
    }, [[1, 3]]),
    compare("zero-seed", {
      ...fixture, scenarios: 17, trials: 3, shardSize: 7, seed: 0,
      profile: { ...fixture.profile, reserve: 60, scenarioReserve: 60 },
    }, [[2, 3]]),
  ]
  assert.equal(new Set(fingerprints).size, fingerprints.length)

  const dir = path.join(temporary, "publication")
  fs.mkdirSync(dir)
  const manifest = path.join(dir, "manifest.json")
  const invalid = path.join(dir, "invalid.json")
  const output = path.join(dir, "summary.json")
  write(manifest, fixture)
  fs.writeFileSync(invalid, "{")
  rejectRust(invalid, 0, 1, output, /line 1/)
  for (const document of [
    { ...fixture, schema: "tft.economy-pilot.v1" },
    { ...fixture, implementation: {} },
    { ...fixture, scenarios: 0 },
    { ...fixture, trials: 100001 },
    { ...fixture, shardSize: 0 },
    { ...fixture, seed: 0x100000000 },
    { ...fixture, profile: { ...fixture.profile, label: "unknown" } },
    { ...fixture, profile: { ...fixture.profile, scenarioReserve: 19 } },
    { ...fixture, profile: { ...fixture.profile, reserve: -1 } },
  ]) {
    write(invalid, document)
    rejectRust(invalid, 0, 1, output, /economy-shard:/)
  }
  for (const [from, to] of [[0, 0], [4, 3], [0, 13], [12, 13], [-1, 1], ["+1", 2], [0, "1.0"]]) {
    rejectRust(manifest, from, to, output, /shard/)
  }
  rejectRust(path.join(temporary, "reserve-sweep", "manifest.json"), 0, 1, output, /economy-shard:/)
  assert.deepEqual(fs.readdirSync(dir).sort(), ["invalid.json", "manifest.json"])

  const missingParent = path.join(dir, "missing", "summary.json")
  rejectRust(manifest, 0, 1, missingParent, /cannot publish/)
  assert(!fs.existsSync(missingParent))
  fs.writeFileSync(output, "keep")
  rejectRust(manifest, 0, 1, output, /cannot publish/)
  assert.equal(fs.readFileSync(output, "utf8"), "keep")
  fs.unlinkSync(output)

  // Both competing runners finish computing, but only one may publish.
  const run = promisify(execFile)
  const race = await Promise.allSettled(Array.from({ length: 2 }, () =>
    run(binary, [manifest, "3", "4", output])))
  assert.equal(race.filter(item => item.status === "fulfilled").length, 1)
  const rejected = race.find(item => item.status === "rejected")
  assert.equal(rejected.reason.code, 1)
  assert.match(rejected.reason.stderr, /cannot publish/)
  const expected = path.join(temporary, "reserve-sweep", "rust-3-4.json")
  assert.deepEqual(fs.readFileSync(output), fs.readFileSync(expected))
  rejectRust(manifest, 3, 4, output, /cannot publish/)
  assert.deepEqual(fs.readFileSync(output), fs.readFileSync(expected))
  assert.deepEqual(fs.readdirSync(dir).sort(), ["invalid.json", "manifest.json", "summary.json"])
  console.log(JSON.stringify({ oracle: ORACLE_SHA, checked, fingerprints }, null, 2))
} finally {
  fs.rmSync(temporary, { recursive: true, force: true })
}
