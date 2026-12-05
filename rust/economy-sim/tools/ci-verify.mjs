import { createHash } from "node:crypto"
import { execFileSync, spawnSync } from "node:child_process"
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { release, tmpdir } from "node:os"
import path from "node:path"
import { fileURLToPath } from "node:url"

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..")
const pin = JSON.parse(readFileSync(new URL("../fixtures/ci-workload.json", import.meta.url), "utf8"))
const mismatches = []
const work = mkdtempSync(path.join(tmpdir(), "economy-sim-ci-"))

function sha256(bytes) {
  return createHash("sha256").update(bytes).digest("hex")
}

function note(message) {
  mismatches.push(message)
  console.error(`mismatch: ${message}`)
}

function git(args, encoding = "utf8") {
  return execFileSync("git", args, { cwd: root, encoding })
}

function binaryPath() {
  if (process.env.ECONOMY_SIM_BIN) return process.env.ECONOMY_SIM_BIN
  const name = process.platform === "win32" ? "economy-sim.exe" : "economy-sim"
  return path.join(root, "rust", "economy-sim", "target", "debug", name)
}

function run(command, args, timeout) {
  const result = spawnSync(command, args, {
    cwd: root,
    encoding: "utf8",
    timeout,
    windowsHide: true,
  })
  return {
    status: result.status,
    stdout: (result.stdout ?? "").replace(/\r\n/g, "\n"),
    stderr: (result.stderr ?? "").replace(/\r\n/g, "\n"),
    error: result.error ? String(result.error.message ?? result.error) : "",
  }
}

function expectRun(label, command, args, expected) {
  const actual = run(command, args, expected.timeout ?? 20_000)
  if (actual.error) note(`${label}: không chạy được (${actual.error})`)
  if (actual.status !== expected.exit) {
    note(`${label}: exit ${actual.status}, muốn ${expected.exit}; stderr=${actual.stderr.trim()}`)
  }
  const stderr = actual.stderr.trim()
  const stdout = actual.stdout.trim()
  if (expected.stderr !== undefined && stderr !== expected.stderr) {
    note(`${label}: stderr ${JSON.stringify(stderr)} muốn ${JSON.stringify(expected.stderr)}`)
  }
  if (expected.stderrIncludes && !stderr.includes(expected.stderrIncludes)) {
    note(`${label}: stderr thiếu ${JSON.stringify(expected.stderrIncludes)}: ${JSON.stringify(stderr)}`)
  }
  if (expected.stdoutIncludes && !stdout.includes(expected.stdoutIncludes)) {
    note(`${label}: stdout thiếu ${JSON.stringify(expected.stdoutIncludes)}`)
  }
  return actual
}

function headerFromArgs(args) {
  const values = new Map()
  for (let index = 0; index < args.length; index += 2) values.set(args[index], Number(args[index + 1]))
  const from = values.get("--from") ?? 0
  const reserve = values.get("--reserve") ?? 30
  let to
  if (values.has("--to")) to = values.get("--to")
  else to = from + (values.get("--scenarios") ?? 1000)
  return {
    seed: values.get("--seed") ?? 20261201,
    from,
    to,
    trials: values.get("--trials") ?? 16,
    threads: values.get("--threads") ?? 1,
    reserve,
    scenarioReserve: values.get("--scenario-reserve") ?? reserve,
  }
}

function readBytes(file) {
  return readFileSync(file)
}

function compareBytes(label, leftName, left, rightName, right) {
  const leftHash = sha256(left)
  const rightHash = sha256(right)
  if (Buffer.compare(left, right) !== 0) {
    const limit = Math.min(left.length, right.length)
    let offset = limit
    for (let index = 0; index < limit; index++) {
      if (left[index] !== right[index]) {
        offset = index
        break
      }
    }
    note(`${label}: ${leftName} ${leftHash} (${left.length} byte) khác ${rightName} ${rightHash} (${right.length} byte) tại offset ${offset}`)
  }
  return { leftHash, rightHash, equal: Buffer.compare(left, right) === 0 }
}

function checkDocument(label, bytes, spec) {
  const digest = sha256(bytes)
  if (bytes.includes(0x0d)) note(`${label}: tài liệu có CR (${digest})`)
  if (bytes.length === 0 || bytes[bytes.length - 1] !== 0x0a) {
    note(`${label}: tài liệu không kết thúc bằng LF`)
  }
  let document
  try {
    document = JSON.parse(bytes.toString("utf8"))
  } catch (error) {
    note(`${label}: JSON không đọc được (${error.message})`)
    return null
  }
  const header = headerFromArgs(spec.args)
  const fields = {
    schema: "tft.economy-kernel.v1",
    referenceCommit: pin.referenceCommit,
    seed: header.seed,
    from: header.from,
    to: header.to,
    trials: header.trials,
    threads: 1,
  }
  for (const [key, expected] of Object.entries(fields)) {
    if (document[key] !== expected) note(`${label}: ${key}=${document[key]} muốn ${expected}`)
  }
  const profile = document.profile ?? {}
  const knobs = {
    label: "synthetic-default-profile",
    reserve: header.reserve,
    scenarioReserve: header.scenarioReserve,
    refreshCost: 2,
    xpPerBuy: 4,
    xpCost: 4,
    shopSize: 5,
  }
  for (const [key, expected] of Object.entries(knobs)) {
    if (profile[key] !== expected) note(`${label}: profile.${key}=${profile[key]} muốn ${expected}`)
  }
  const badNumbers = []
  walkIntegers(document, "$", badNumbers)
  if (badNumbers.length) note(`${label}: số không phải integer an toàn: ${badNumbers.slice(0, 5).join(", ")}`)
  const rows = document.rows ?? []
  if (rows.length !== header.to - header.from) {
    note(`${label}: ${rows.length} hàng, muốn ${header.to - header.from}`)
  }
  const rowsBytes = Buffer.from(JSON.stringify(rows))
  const rowsHash = sha256(rowsBytes)
  if (document.rowsSha256 !== rowsHash) {
    note(`${label}: rowsSha256 ${document.rowsSha256} khác JSON.stringify(rows) ${rowsHash}`)
  }
  if (spec.rowsSha256 && rowsHash !== spec.rowsSha256) {
    note(`${label}: rowsSha256 ${rowsHash} khác pin ${spec.rowsSha256}`)
  }
  if (spec.documentSha256 && digest !== spec.documentSha256) {
    note(`${label}: documentSha256 ${digest} khác pin ${spec.documentSha256}`)
  }
  const violations = numericViolations(document, header)
  if (violations.length) note(`${label}: phạm vi số: ${violations.slice(0, 8).join("; ")}`)
  return { digest, rowsHash, document, violations: violations.length }
}

function walkIntegers(value, place, bad) {
  if (Array.isArray(value)) {
    value.forEach((item, index) => walkIntegers(item, `${place}[${index}]`, bad))
    return
  }
  if (value && typeof value === "object") {
    for (const [key, item] of Object.entries(value)) walkIntegers(item, `${place}.${key}`, bad)
    return
  }
  if (typeof value === "number" && !Number.isSafeInteger(value)) bad.push(place)
}

function numericViolations(document, header) {
  const violations = []
  const trials = header.trials
  document.rows.forEach((row, index) => {
    const id = header.from + index
    const scenario = row.scenario
    const where = `id ${scenario?.id}`
    if (scenario.id !== id) violations.push(`${where} không theo thứ tự ${id}`)
    if (scenario.level !== 5 + (id % 4)) violations.push(`${where} level ${scenario.level}`)
    if (scenario.targetTier !== 1 + Math.floor(id / 4) % 4) violations.push(`${where} targetTier`)
    if (scenario.need !== 1 + Math.floor(id / 16) % 3) violations.push(`${where} need`)
    if (scenario.xpRemaining < 1 || scenario.xpRemaining > 12) violations.push(`${where} xpRemaining`)
    if (scenario.gold < header.scenarioReserve) violations.push(`${where} gold ${scenario.gold}`)
    if (scenario.available < 0 || scenario.others < 0 || scenario.currentTargets < 0) {
      violations.push(`${where} pool âm`)
    }
    if (scenario.currentTargets > scenario.available || scenario.currentTargets > 5) {
      violations.push(`${where} currentTargets`)
    }
    if (!["open", "contested", "depleted"].includes(scenario.poolPressure)) {
      violations.push(`${where} poolPressure`)
    }
    for (const name of ["hold", "roll", "level_then_roll"]) {
      const arm = row.arms[name]
      if (arm.hit < 0 || arm.hit > trials) violations.push(`${where} ${name}.hit`)
      if (arm.copies < 0 || arm.copies > scenario.need * trials || arm.copies > scenario.available * trials) {
        violations.push(`${where} ${name}.copies ${arm.copies}`)
      }
      if (arm.gold < header.reserve * trials || arm.gold > scenario.gold * trials) {
        violations.push(`${where} ${name}.gold ${arm.gold}`)
      }
      if (arm.interest < 0 || arm.interest > 5 * trials) violations.push(`${where} ${name}.interest`)
      if (arm.refreshes < 0) violations.push(`${where} ${name}.refreshes`)
    }
    if (row.arms.hold.refreshes !== 0) violations.push(`${where} hold.refresh`)
    if (row.arms.hold.level !== scenario.level * trials) violations.push(`${where} hold.level`)
    if (row.arms.roll.level !== scenario.level * trials) violations.push(`${where} roll.level`)
    if (row.arms.level_then_roll.level !== (scenario.level + 1) * trials) {
      violations.push(`${where} level_then_roll.level`)
    }
    for (const name of ["roll_vs_hold", "level_vs_roll"]) {
      const pair = row.pairedHit[name]
      if (pair.gain < 0 || pair.loss < 0 || pair.gain + pair.loss > trials) {
        violations.push(`${where} ${name}`)
      }
    }
  })
  return violations
}

function sourceChecks() {
  const report = {}
  const upstream = git(["show", `${pin.referenceCommit}:scripts/economy-pilot/simulation.js`], "buffer")
  const local = readFileSync(path.join(root, "rust", "economy-sim", "reference", "simulation.js"))
  report.upstreamContentSha256 = sha256(upstream)
  if (report.upstreamContentSha256 !== pin.upstreamContentSha256) {
    note(`simulation.js gốc ${report.upstreamContentSha256} khác pin ${pin.upstreamContentSha256}`)
  }
  const upstreamLines = upstream.toString("utf8").replace(/\r\n/g, "\n").replace(/\n$/, "").split("\n")
  const localLines = local.toString("utf8").replace(/\r\n/g, "\n").replace(/\n$/, "").split("\n")
  if (upstreamLines.length !== localLines.length) {
    note(`simulation.js lệch số dòng: gốc ${upstreamLines.length}, vendored ${localLines.length}`)
  }
  const changed = []
  for (let index = 0; index < Math.max(upstreamLines.length, localLines.length); index++) {
    if (upstreamLines[index] !== localLines[index]) changed.push(index + 1)
  }
  const importOnly = changed.every(line => String(localLines[line - 1] ?? "").startsWith("import "))
  if (changed.length !== 2 || !importOnly) {
    note(`simulation.js khác ngoài hai dòng import: dòng ${changed.join(",")}`)
  }
  const body = localLines.filter(line => !line.startsWith("import ")).join("\n").trim()
  report.bodySha256 = sha256(Buffer.from(body))
  if (report.bodySha256 !== pin.upstreamBodySha256) {
    note(`phần thân simulation.js ${report.bodySha256} khác pin ${pin.upstreamBodySha256}`)
  }
  for (const [name, spec, blob] of [
    ["profile.js", "src/data/profile.js", pin.profileBlob],
    ["odds.js", "src/engine/odds.js", pin.oddsBlob],
  ]) {
    const head = git(["rev-parse", `HEAD:${spec}`]).trim()
    const reference = git(["rev-parse", `${pin.referenceCommit}:${spec}`]).trim()
    report[name] = { head, reference }
    if (head !== reference || head !== blob) {
      note(`${name}: HEAD ${head}, ${pin.referenceCommit.slice(0, 7)} ${reference}, pin ${blob}`)
    }
  }
  const fixtureSpec = "rust/economy-sim/fixtures/parity.json"
  const fixtureBlob = git(["rev-parse", `HEAD:${fixtureSpec}`]).trim()
  const fixtureWorktree = sha256(readFileSync(path.join(root, fixtureSpec)))
  const fixtureGitBytes = git(["show", `HEAD:${fixtureSpec}`], "buffer")
  report.fixture = {
    blob: fixtureBlob,
    worktreeSha256: fixtureWorktree,
    gitSha256: sha256(fixtureGitBytes),
    crlf: readFileSync(path.join(root, fixtureSpec)).includes(0x0d),
  }
  if (fixtureBlob !== pin.fixtureBlob) note(`fixture blob ${fixtureBlob} khác pin ${pin.fixtureBlob}`)
  if (report.fixture.gitSha256 !== pin.fixtureContentSha256) {
    note(`fixture git bytes ${report.fixture.gitSha256} khác pin ${pin.fixtureContentSha256}`)
  }
  if (fixtureWorktree !== pin.fixtureContentSha256) {
    note(`fixture working tree ${fixtureWorktree} khác pin ${pin.fixtureContentSha256}; crlf=${report.fixture.crlf}`)
  }
  const fixtureCheck = run(process.execPath, ["rust/economy-sim/tools/make-fixtures.mjs", "--check"], 60_000)
  report.fixtureRegenerated = fixtureCheck.status === 0
  if (fixtureCheck.status !== 0) {
    note(`make-fixtures --check thoát ${fixtureCheck.status}: ${fixtureCheck.stderr.trim() || fixtureCheck.stdout.trim()}`)
  }
  return report
}

function batchFile(label, command, args) {
  const file = path.join(work, `${label}.json`)
  const result = run(command, [...args, "--output", file], 120_000)
  if (result.error || result.status !== 0) {
    note(`${label}: batch thoát ${result.status} ${result.error} ${result.stderr.trim()}`)
    return null
  }
  return readBytes(file)
}

function cliErrors(rustBin) {
  const node = [process.execPath, "rust/economy-sim/tools/node-batch.mjs"]
  const shared = [
    { args: ["batch", "--threads", "2"], exit: 1, stderr: "invalid threads: expected an integer in [1, 1]" },
    { args: ["batch", "--threads", "0"], exit: 1, stderr: "invalid threads: expected an integer in [1, 1]" },
    { args: ["batch", "--seed", "-1"], exit: 1, stderr: "invalid seed: expected an integer" },
    { args: ["batch", "--seed", "4294967296"], exit: 1, stderr: "invalid seed: expected an integer in [0, 4294967295]" },
    { args: ["batch", "--seed", "1.5"], exit: 1, stderr: "invalid seed: expected an integer" },
    { args: ["batch", "--from", "-1"], exit: 1, stderr: "invalid from: expected an integer" },
    { args: ["batch", "--from", "10000001"], exit: 1, stderr: "invalid from: expected an integer in [0, 10000000]" },
    { args: ["batch", "--to", "0"], exit: 1, stderr: "invalid to: expected an integer in [1, 10000000]" },
    { args: ["batch", "--to", "10000001"], exit: 1, stderr: "invalid to: expected an integer in [1, 10000000]" },
    { args: ["batch", "--scenarios", "0"], exit: 1, stderr: "invalid scenarios: expected an integer in [1, 10000000]" },
    { args: ["batch", "--trials", "0"], exit: 1, stderr: "invalid trials: expected an integer in [1, 100000]" },
    { args: ["batch", "--trials", "100001"], exit: 1, stderr: "invalid trials: expected an integer in [1, 100000]" },
    { args: ["batch", "--reserve", "61"], exit: 1, stderr: "invalid reserve: expected an integer in [0, 60]" },
    { args: ["batch", "--scenario-reserve", "10"], exit: 1, stderr: "invalid scenario reserve: expected an integer in [30, 60]" },
    { args: ["batch", "--reserve", "10", "--scenario-reserve", "9"], exit: 1, stderr: "invalid scenario reserve: expected an integer in [10, 60]" },
    { args: ["batch", "--reserve", "10", "--scenario-reserve", "61"], exit: 1, stderr: "invalid scenario reserve: expected an integer in [0, 60]" },
    { args: ["batch", "--from", "5", "--to", "5"], exit: 1, stderr: "invalid id range: expected 0 <= from < to <= 10000000, got 5..5" },
    { args: ["batch", "--from", "10000000", "--scenarios", "1"], exit: 1, stderr: "invalid id range: expected 0 <= from < to <= 10000000, got 10000000..10000001" },
    { args: ["batch", "--from", "1", "--to", "3", "--scenarios", "1"], exit: 1, stderr: "pass only one of --to and --scenarios" },
    { args: ["batch", "--seed"], exit: 1, stderr: "missing value for --seed" },
    { args: ["batch", "--output"], exit: 1, stderr: "missing value for --output" },
    { args: ["batch", "--foo"], exit: 1, stderr: "unexpected option: --foo" },
  ]
  for (const item of shared) {
    expectRun(`rust ${item.args.join(" ")}`, rustBin, item.args, item)
    expectRun(`node ${item.args.join(" ")}`, node[0], [...node.slice(1), ...item.args], item)
  }
  expectRun("rust no-args", rustBin, [], { exit: 1, stderrIncludes: "usage: economy-sim batch" })
  expectRun("rust unknown", rustBin, ["unknown"], { exit: 1, stderrIncludes: "unknown command: unknown" })
  expectRun("rust help", rustBin, ["help"], { exit: 0, stdoutIncludes: "usage: economy-sim batch" })
  expectRun("rust check missing", rustBin, ["check"], { exit: 1, stderr: "check requires --input PATH" })
  expectRun("rust check option", rustBin, ["check", "--nope"], { exit: 1, stderr: "unexpected option for check: --nope" })
  const missing = path.join(work, "missing.json")
  expectRun("rust check absent", rustBin, ["check", "--input", missing], {
    exit: 1,
    stderrIncludes: `failed to read ${missing}`,
  })
  const bad = path.join(work, "bad.json")
  writeFileSync(bad, "{")
  expectRun("rust check json", rustBin, ["check", "--input", bad], { exit: 1, stderrIncludes: "invalid JSON" })
  return shared.length
}

function checkMutations(rustBin, rustBytes) {
  const document = JSON.parse(rustBytes.toString("utf8"))
  const cases = [
    {
      name: "schema",
      edit(copy) { copy.schema = "nope" },
      includes: "schema mismatch: nope",
    },
    {
      name: "threads",
      edit(copy) { copy.threads = 2 },
      includes: "this kernel is single-threaded; file has threads=2",
    },
    {
      name: "hash",
      edit(copy) { copy.rowsSha256 = "0".repeat(64) },
      includes: "rowsSha256 mismatch:",
    },
    {
      name: "rows",
      edit(copy) { copy.rows[0].arms.hold.hit += 1 },
      includes: "row values differ from this kernel",
    },
  ]
  for (const item of cases) {
    const copy = structuredClone(document)
    item.edit(copy)
    const file = path.join(work, `mut-${item.name}.json`)
    writeFileSync(file, `${JSON.stringify(copy)}\n`)
    expectRun(`rust check ${item.name}`, rustBin, ["check", "--input", file], {
      exit: 1,
      stderrIncludes: item.includes,
      timeout: 120_000,
    })
  }
}

function runWorkload(rustBin, spec) {
  const rustBytes = batchFile(`${spec.name}-rust`, rustBin, ["batch", ...spec.args])
  const nodeBytes = batchFile(`${spec.name}-node`, process.execPath, [
    "rust/economy-sim/tools/node-batch.mjs",
    "batch",
    ...spec.args,
  ])
  if (!rustBytes || !nodeBytes) return null
  const compared = compareBytes(spec.name, "rust", rustBytes, "node", nodeBytes)
  const checked = checkDocument(`${spec.name}/rust`, rustBytes, spec)
  checkDocument(`${spec.name}/node`, nodeBytes, spec)
  return {
    name: spec.name,
    rowsSha256: checked?.rowsHash ?? null,
    documentSha256: compared.leftHash,
    nodeDocumentSha256: compared.rightHash,
    bytesEqual: compared.equal,
  }
}

function summarize(report) {
  const lines = [
    `### economy-sim ${report.runner}`,
    "",
    `- OS: \`${report.platform} ${report.release} ${report.arch}\``,
    `- Node: \`${report.node}\``,
    `- Workload ghim: \`${report.pinned?.name ?? "không chạy"}\``,
    `- rowsSha256: \`${report.pinned?.rowsSha256 ?? ""}\``,
    `- documentSha256: \`${report.pinned?.documentSha256 ?? ""}\``,
    `- Byte Node/Rust trùng: ${report.pinned?.bytesEqual ? "có" : "không"}`,
    `- Mismatch: ${report.mismatches.length}`,
  ]
  if (report.mismatches.length) {
    lines.push("", ...report.mismatches.slice(0, 20).map(item => `- ${item}`))
  }
  lines.push("")
  const text = `${lines.join("\n")}\n`
  if (process.env.GITHUB_STEP_SUMMARY) {
    writeFileSync(process.env.GITHUB_STEP_SUMMARY, text, { flag: "a" })
  }
}

const report = {
  schema: "tft.economy-kernel.ci-report.v1",
  runner: process.env.RUNNER_OS ?? process.platform,
  platform: process.platform,
  release: release(),
  arch: process.arch,
  node: process.version,
  referenceCommit: pin.referenceCommit,
}
try {
  report.source = sourceChecks()
  const rustBin = binaryPath()
  report.binary = path.relative(root, rustBin)
  report.workloads = [pin.pinned, ...pin.boundaries].map(spec => runWorkload(rustBin, spec))
  report.pinned = report.workloads[0]
  report.cliSharedCases = cliErrors(rustBin)
  const pinnedBytes = readFileSync(path.join(work, `${pin.pinned.name}-rust.json`))
  checkMutations(rustBin, pinnedBytes)
  const check = run(rustBin, ["check", "--input", path.join(work, `${pin.pinned.name}-node.json`)], 120_000)
  if (check.status !== 0 || !check.stdout.includes("parity ok")) {
    note(`rust check trên JSON Node thoát ${check.status}: ${check.stderr.trim()} ${check.stdout.trim()}`)
  }
} catch (error) {
  note(error.stack || error.message)
} finally {
  rmSync(work, { recursive: true, force: true })
}
report.mismatches = mismatches
summarize(report)
console.log(JSON.stringify(report))
if (mismatches.length) process.exitCode = 1
