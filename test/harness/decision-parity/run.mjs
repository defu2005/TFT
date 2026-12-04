// Offline decision oracle for the Node entry points at the pinned master commit.
// Importing this file does not run the CLI.

import { execFileSync, spawn } from "node:child_process"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { pathToFileURL, fileURLToPath } from "node:url"

const HERE = path.dirname(fileURLToPath(import.meta.url))
export const ROOT = path.resolve(HERE, "../../..")
export const MANIFEST_PATH = path.join(HERE, "cases", "manifest.json")
export const ORACLE_PATH = path.join(HERE, "expected", "oracle.json")
export const BASE = "013450a6d57ad766401660e6999fa92f99cceb42"

// Fields produced by the clock or the profiler. Everything else is locked.
export const VOLATILE_RECORD_KEYS = Object.freeze(["ts", "latencyMs"])

// Comparison form for a later Rust port. Not a second decision implementation.
const NUMBER_SCALE = 1_000_000

// A historical command must still work when the current source or node_modules is absent.
let z, registerTools
if (!isDirectExecution() || process.argv[2] === "check") {
  const [zod, tools] = await Promise.all([
    import("zod"),
    import("../../../src/mcp/tools.js"),
  ])
  z = zod.z
  registerTools = tools.registerTools
}

const MCP_INPUT_KEYS = Object.freeze([
  "bench",
  "board",
  "freeRolls",
  "gold",
  "hp",
  "hudGoldUnknown",
  "hudLevelUnknown",
  "level",
  "shop",
  "shopUnknownSlots",
  "stage",
  "target",
])

const SHOP_UNIT_KEYS = Object.freeze([
  "champsAtCost",
  "copiesOwned",
  "cost",
  "id",
  "poolCopies",
  "price",
  "priority",
  "takenByOthers",
])

const TARGET_KEYS = Object.freeze(["champsAtCost", "copiesLeft", "cost", "id", "priority"])
const OWNED_KEYS = Object.freeze(["id", "priority", "sellValue", "star"])

export function loadManifest() {
  return JSON.parse(fs.readFileSync(MANIFEST_PATH, "utf8"))
}

export function loadCases() {
  const manifest = loadManifest()
  if (manifest.base !== BASE) {
    throw new Error(`manifest base ${manifest.base} khác ${BASE}`)
  }
  const cases = []
  for (const source of manifest.sources ?? []) {
    const relative = source.path
    const absolute = path.resolve(ROOT, relative ?? "")
    const fromRoot = path.relative(ROOT, absolute)
    if (!relative || path.isAbsolute(relative) || !fromRoot ||
        fromRoot === ".." || fromRoot.startsWith(`..${path.sep}`)) {
      throw new Error(`source path không hợp lệ: ${relative}`)
    }
    const data = JSON.parse(fs.readFileSync(absolute, "utf8"))
    if (data.synthetic !== true) throw new Error(`${relative} không đánh dấu synthetic`)
    if (!Array.isArray(data.frames) || data.frames.length === 0) {
      throw new Error(`${relative} không có frames`)
    }
    data.frames.forEach((frame, index) => {
      cases.push({
        id: `${source.id}#${index}`,
        intent: "existing-synthetic",
        source: relative,
        input: frame,
      })
    })
  }
  for (const item of manifest.minimal ?? []) {
    cases.push({
      id: item.id,
      intent: item.intent,
      source: "test/harness/decision-parity/cases/manifest.json",
      input: item.input,
    })
  }
  const ids = new Set()
  for (const item of cases) {
    if (ids.has(item.id)) throw new Error(`trùng id ${item.id}`)
    ids.add(item.id)
  }
  return cases
}

export function loadOracle() {
  return JSON.parse(fs.readFileSync(ORACLE_PATH, "utf8"))
}

export function canonical(value) {
  return JSON.stringify(sortValue(roundValue(value)), null, 2)
}

function roundValue(value) {
  if (Array.isArray(value)) return value.map(roundValue)
  if (value && typeof value === "object") {
    const out = {}
    for (const key of Object.keys(value)) out[key] = roundValue(value[key])
    return out
  }
  if (typeof value === "number" && Number.isFinite(value)) {
    return Math.round(value * NUMBER_SCALE) / NUMBER_SCALE
  }
  return value
}

function sortValue(value) {
  if (Array.isArray(value)) return value.map(sortValue)
  if (value && typeof value === "object") {
    const out = {}
    for (const key of Object.keys(value).sort()) out[key] = sortValue(value[key])
    return out
  }
  return value
}

function stripRecord(record) {
  const out = { ...record }
  for (const key of VOLATILE_RECORD_KEYS) delete out[key]
  return out
}

export function projectCliLine(record) {
  const decision = record.decision
  const state = record.state
  return {
    level: state.hudLevelUnknown || state.level == null ? "?" : String(state.level),
    gold: state.hudGoldUnknown || state.gold == null ? "?" : String(state.gold),
    hp: String(state.hp),
    stage: String(state.stage),
    action: decision.action,
    slot: decision.slot >= 0 ? String(decision.slot) : null,
    score: String(decision.score),
    text: record.reason.text,
  }
}

export function parseCliLine(line) {
  const match = line.match(
    /^(\S+) level=(\S+) gold=(\S+) hp=(\S+) stage=(\S+) action=(\S+)(?: slot=(-?\d+))? score=(\S+) ms=(\S+) ([\s\S]*)$/,
  )
  if (!match) return null
  return {
    level: match[2],
    gold: match[3],
    hp: match[4],
    stage: match[5],
    action: match[6],
    slot: match[7] ?? null,
    score: match[8],
    text: match[10],
  }
}

function isDecisionLine(line) {
  return /^\S+ level=\S+ gold=\S+ hp=\S+ stage=\S+ action=\S+/.test(line)
}

function mcpServer() {
  const server = {
    handlers: new Map(),
    configs: new Map(),
    registerTool(name, config, handler) {
      this.handlers.set(name, handler)
      this.configs.set(name, config)
    },
  }
  registerTools(server, { coach: { getState: () => ({}), recent: () => [] }, rules: null, profile: null })
  return server
}

export function mcpInputSchema() {
  return z.object(mcpServer().configs.get("tft_evaluate_state").inputSchema)
}

function objectKeys(schema) {
  let current = schema
  const seen = new Set()
  while (current && !seen.has(current)) {
    seen.add(current)
    if (current.shape) return Object.keys(current.shape).sort()
    if (current.element) {
      current = current.element
      continue
    }
    if (typeof current.unwrap === "function") {
      current = current.unwrap()
      continue
    }
    break
  }
  return null
}

export function lockedSchemaKeys() {
  const shape = mcpServer().configs.get("tft_evaluate_state").inputSchema
  return {
    state: Object.keys(shape).sort(),
    shopUnit: objectKeys(shape.shop),
    target: objectKeys(shape.target),
    owned: objectKeys(shape.board),
    bench: objectKeys(shape.bench),
  }
}

export async function evaluateMcp(input) {
  const server = mcpServer()
  const schema = z.object(server.configs.get("tft_evaluate_state").inputSchema)
  const parsed = schema.parse(structuredClone(input))
  const raw = await server.handlers.get("tft_evaluate_state")(parsed)
  if (!raw?.content?.[0] || raw.content[0].type !== "text") {
    throw new Error("tft_evaluate_state không trả content text")
  }
  return JSON.parse(raw.content[0].text)
}

function cliEnv(replayPath, logPath) {
  return {
    PATH: process.env.PATH ?? "",
    HOME: process.env.HOME ?? "",
    LANG: process.env.LANG ?? "C",
    TFT_SOURCE: "replay",
    TFT_REPLAY: replayPath,
    TFT_LOG: logPath,
    TFT_INTERVAL_MS: "40",
  }
}

function runCliProcess(replayPath, frameCount) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tft-decision-parity-"))
  const logPath = path.join(dir, "decisions.jsonl")
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [path.join(ROOT, "src", "main.js")], {
      cwd: ROOT,
      env: cliEnv(replayPath, logPath),
      stdio: ["ignore", "ignore", "pipe"],
    })
    let stderr = ""
    let settled = false
    const done = (error, value) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      fs.rmSync(dir, { recursive: true, force: true })
      if (error) reject(error)
      else resolve(value)
    }
    const timer = setTimeout(() => {
      child.kill("SIGKILL")
      done(new Error(`CLI quá 8s, stderr:\n${stderr}`))
    }, 8000)
    child.stderr.on("data", (chunk) => {
      stderr += chunk.toString("utf8")
      const decisions = stderr.split("\n").filter(isDecisionLine)
      if (decisions.length >= frameCount) child.kill("SIGINT")
    })
    child.on("error", (error) => done(error))
    child.on("exit", () => {
      try {
        const logged = fs.existsSync(logPath)
          ? fs.readFileSync(logPath, "utf8").split("\n").filter(Boolean)
          : []
        const lines = stderr.split("\n").filter(isDecisionLine)
        if (logged.length < frameCount || lines.length < frameCount) {
          done(new Error(`CLI thiếu bản ghi log=${logged.length} stderr=${lines.length}\n${stderr}`))
          return
        }
        done(null, {
          records: logged.slice(0, frameCount).map((line) => JSON.parse(line)),
          lines: lines.slice(0, frameCount),
        })
      } catch (error) {
        done(error)
      }
    })
  })
}

async function evaluateCli(cases) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tft-decision-parity-replay-"))
  const replayPath = path.join(dir, "replay.json")
  const fixture = {
    synthetic: true,
    note: "Ca synthetic của decision-parity. Không phải payload Live Client.",
    frames: cases.map((item) => item.input),
  }
  fs.writeFileSync(replayPath, JSON.stringify(fixture))
  try {
    const { records, lines } = await runCliProcess(replayPath, cases.length)
    return cases.map((item, index) => {
      const record = records[index]
      const parsed = parseCliLine(lines[index])
      const projected = projectCliLine(record)
      return { id: item.id, record, stderr: parsed, projected }
    })
  } finally {
    fs.rmSync(dir, { recursive: true, force: true })
  }
}

export async function evaluate(cases) {
  const mcp = []
  for (const item of cases) mcp.push({ id: item.id, body: await evaluateMcp(item.input) })
  const cli = await evaluateCli(cases)
  if (cli.length !== cases.length) throw new Error("số bản ghi CLI khác số ca")
  return cases.map((item, index) => ({
    id: item.id,
    intent: item.intent,
    mcp: mcp[index].body,
    cli: {
      record: stripRecord(cli[index].record),
      stderrMatchesRecord: canonical(cli[index].stderr) === canonical(cli[index].projected),
      stderr: cli[index].stderr,
      projected: cli[index].projected,
    },
  }))
}

function preview(actual, expected) {
  const left = canonical(expected).split("\n")
  const right = canonical(actual).split("\n")
  const lines = []
  const count = Math.max(left.length, right.length)
  for (let i = 0; i < count && lines.length < 24; i++) {
    if (left[i] !== right[i]) {
      lines.push(`- ${left[i] ?? ""}`)
      lines.push(`+ ${right[i] ?? ""}`)
    }
  }
  return lines.join("\n")
}

export async function check(options = {}) {
  const failures = []
  let cases = loadCases()
  if (options.transformInput) cases = cases.map((item) => options.transformInput(item) ?? item)
  const schemaKeys = lockedSchemaKeys()
  if (canonical(schemaKeys.state) !== canonical([...MCP_INPUT_KEYS])) {
    failures.push({ id: "(schema)", interface: "mcp", message: `khóa input MCP đổi: ${schemaKeys.state.join(", ")}` })
  }
  if (canonical(schemaKeys.shopUnit) !== canonical([...SHOP_UNIT_KEYS])) {
    failures.push({ id: "(schema)", interface: "mcp", message: `khóa shop unit đổi: ${schemaKeys.shopUnit.join(", ")}` })
  }
  if (canonical(schemaKeys.target) !== canonical([...TARGET_KEYS])) {
    failures.push({ id: "(schema)", interface: "mcp", message: `khóa target đổi: ${schemaKeys.target.join(", ")}` })
  }
  if (canonical(schemaKeys.owned) !== canonical([...OWNED_KEYS]) || canonical(schemaKeys.bench) !== canonical([...OWNED_KEYS])) {
    failures.push({ id: "(schema)", interface: "mcp", message: "khóa board/bench đổi" })
  }

  const actual = await evaluate(cases)
  let oracle
  try {
    oracle = loadOracle()
  } catch (error) {
    return {
      ok: false,
      failures: [{ id: "(oracle)", interface: "expected", message: `chưa có oracle: ${error.message}` }],
      counts: { cases: cases.length, failures: 1 },
      summary: "thiếu expected/oracle.json",
    }
  }
  if (options.transformExpected) oracle = options.transformExpected(oracle)
  if (oracle.generatedFrom !== BASE) {
    failures.push({ id: "(oracle)", interface: "expected", message: `generatedFrom ${oracle.generatedFrom} khác ${BASE}` })
  }
  const expectedIds = Object.keys(oracle.cases ?? {}).sort()
  const actualIds = actual.map((item) => item.id).sort()
  if (canonical(expectedIds) !== canonical(actualIds)) {
    failures.push({
      id: "(cases)",
      interface: "expected",
      message: `tập id khác oracle\nexpected ${expectedIds.join(", ")}\nactual ${actualIds.join(", ")}`,
    })
  }
  for (const item of actual) {
    const expected = oracle.cases?.[item.id]
    if (!expected) continue
    if (!item.cli.stderr) {
      failures.push({ id: item.id, interface: "cli", message: "không parse được dòng stderr" })
    } else if (!item.cli.stderrMatchesRecord) {
      failures.push({
        id: item.id,
        interface: "cli",
        message: `dòng stderr khác bản ghi JSONL\n${preview(item.cli.stderr, item.cli.projected)}`,
      })
    }
    if (canonical(item.mcp) !== canonical(expected.mcp)) {
      failures.push({ id: item.id, interface: "mcp", message: preview(item.mcp, expected.mcp) })
    }
    if (canonical(item.cli.record) !== canonical(expected.cli.record)) {
      failures.push({ id: item.id, interface: "cli", message: preview(item.cli.record, expected.cli.record) })
    }
  }
  const summary = failures.length === 0
    ? `${cases.length} ca, MCP và CLI khớp oracle`
    : failures.map((failure) => `${failure.id} [${failure.interface}] ${failure.message}`).join("\n\n")
  return { ok: failures.length === 0, failures, counts: { cases: cases.length, failures: failures.length }, summary }
}

async function withHistoricalCheckout(action, { compareExpected = false } = {}) {
  const git = (args) => execFileSync("git", ["--no-replace-objects", ...args], {
    cwd: ROOT,
    env: { ...process.env, GIT_NO_LAZY_FETCH: "1" },
    stdio: ["ignore", "ignore", "pipe"],
  })
  try {
    git(["cat-file", "-e", `${BASE}^{commit}`])
  } catch (error) {
    throw new Error(`không đọc được commit pin ${BASE} từ Git cục bộ; hãy lấy đúng SHA trước khi chạy lại: ${error.message}`)
  }

  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tft-decision-historical-"))
  try {
    const checkout = path.join(dir, "checkout")
    const archive = path.join(dir, "source.tar")
    fs.mkdirSync(checkout)
    try {
      git(["archive", "--format=tar", "--output", archive, BASE])
      execFileSync("tar", ["-xf", archive, "-C", checkout])
    } catch (error) {
      throw new Error(`không dựng được checkout pin ${BASE}; cần đủ Git objects cục bộ: ${error.message}`)
    }

    // Validate every production fixture before overlaying the harness onto the pinned tree.
    const manifest = fs.readFileSync(MANIFEST_PATH, "utf8")
    for (const { path: fixture } of JSON.parse(manifest).sources ?? []) {
      try {
        git(["cat-file", "-e", `${BASE}:${fixture}`])
      } catch (error) {
        throw new Error(`không đọc được fixture ${fixture} tại commit pin ${BASE}: ${error.message}`)
      }
    }

    try {
      execFileSync("npm", ["ci", "--offline", "--ignore-scripts", "--no-audit", "--no-fund"], {
        cwd: checkout,
        stdio: ["ignore", "ignore", "pipe"],
      })
    } catch (error) {
      throw new Error(`không cài được dependency offline từ lockfile tại ${BASE}; hãy nạp npm cache: ${error.message}`)
    }

    const harness = path.join(checkout, path.relative(ROOT, HERE))
    const runner = path.join(harness, "run.mjs")
    fs.mkdirSync(path.join(harness, "cases"), { recursive: true })
    fs.copyFileSync(fileURLToPath(import.meta.url), runner)
    fs.writeFileSync(path.join(harness, "cases", "manifest.json"), manifest)
    if (compareExpected) {
      fs.mkdirSync(path.join(harness, "expected"))
      fs.copyFileSync(ORACLE_PATH, path.join(harness, "expected", "oracle.json"))
    }
    return await action(await import(pathToFileURL(runner).href))
  } finally {
    fs.rmSync(dir, { recursive: true, force: true })
  }
}

export async function pin() {
  return withHistoricalCheckout(async (historical) => {
    const report = await historical.check()
    return { ...report, summary: `checkout pin ${BASE}\n${report.summary}` }
  }, { compareExpected: true })
}

export async function buildOracle() {
  const cases = loadCases()
  const actual = await evaluate(cases)
  for (const item of actual) {
    if (!item.cli.stderr || !item.cli.stderrMatchesRecord) {
      throw new Error(`${item.id}: stderr CLI không khớp bản ghi JSONL`)
    }
  }
  return {
    schema: "tft.decision-parity.expected.v1",
    generatedFrom: BASE,
    volatileRecordKeys: [...VOLATILE_RECORD_KEYS],
    numberScale: NUMBER_SCALE,
    cases: Object.fromEntries(actual.map((item) => [item.id, { mcp: item.mcp, cli: { record: item.cli.record } }])),
  }
}

export async function generate() {
  const oracle = await withHistoricalCheckout((historical) => historical.buildOracle())
  fs.mkdirSync(path.dirname(ORACLE_PATH), { recursive: true })
  fs.writeFileSync(ORACLE_PATH, `${canonical(oracle)}\n`)
  return { cases: Object.keys(oracle.cases).length, path: path.relative(ROOT, ORACLE_PATH) }
}

function isDirectExecution() {
  if (!process.argv[1]) return false
  return import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href
}

async function main() {
  const command = process.argv[2]
  if (command === "check") {
    const report = await check()
    process.stdout.write(`${report.summary}\n`)
    process.exitCode = report.ok ? 0 : 1
    return
  }
  if (command === "pin") {
    const report = await pin()
    process.stdout.write(`${report.summary}\n`)
    process.exitCode = report.ok ? 0 : 1
    return
  }
  if (command === "generate") {
    const result = await generate()
    process.stdout.write(`đã ghi ${result.path} (${result.cases} ca)\n`)
    return
  }
  process.stderr.write("dùng: node test/harness/decision-parity/run.mjs check|pin|generate\n")
  process.exitCode = 2
}

if (isDirectExecution() && ["check", "pin", "generate"].includes(process.argv[2])) {
  main().catch((error) => {
    process.stderr.write(`${error.stack ?? error}\n`)
    process.exitCode = 1
  })
}
