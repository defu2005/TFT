import { execFile, spawn } from "node:child_process"
import { createHash } from "node:crypto"
import { createWriteStream } from "node:fs"
import { mkdir, open, readFile, writeFile } from "node:fs/promises"
import { join, resolve } from "node:path"
import { finished, pipeline } from "node:stream/promises"
import { fileURLToPath } from "node:url"
import { parseArgs, promisify } from "node:util"

const usage = "node scripts/run-set19-screen-pilot.js --profile FILE --config FILE --output NEW_DIR " +
  "[--width 1920 --height 1080 --fps 15 --seconds 25 --stride 2 --max-age-ms 450]"
const defaults = { width: "1920", height: "1080", fps: "15", seconds: "25", stride: "2", "max-age-ms": "450" }
const script = relative => fileURLToPath(new URL(relative, import.meta.url))
const exec = promisify(execFile)
const writeJson = (path, value) => writeFile(path, JSON.stringify(value, null, 2) + "\n", "utf8")

function expectExit(child, name) {
  return new Promise((resolve, reject) => {
    child.once("error", error => reject(Error(`${name} could not start: ${error.message}`)))
    child.once("close", (code, signal) => code === 0 ? resolve() : reject(Error(`${name} exited with ${signal ?? code}`)))
  })
}

async function recordSession(args, tracePath, terminalPath, diagnosticPath) {
  const diagnostic = await open(diagnosticPath, "wx")
  try {
    const display = spawn(process.execPath, [script("./show-set19-suggestions.js"), "--live-clock", "--timings", terminalPath],
      { stdio: ["pipe", "inherit", "inherit"] })
    const capture = spawn(process.execPath, [script("./replay-set19-hud.js"), ...args],
      { stdio: ["ignore", "pipe", diagnostic.fd] })
    const trace = createWriteStream(tracePath, { flags: "wx" })
    capture.stdout.pipe(trace)
    const completed = [expectExit(capture, "capture"), expectExit(display, "terminal"),
      finished(trace), pipeline(capture.stdout, display.stdin)]
    try {
      await Promise.all(completed)
    } catch (error) {
      capture.kill()
      display.kill()
      trace.destroy()
      await Promise.allSettled(completed)
      throw error
    }
  } finally {
    await diagnostic.close()
  }
}

async function main() {
  const { values } = parseArgs({ options: {
    profile: { type: "string" }, config: { type: "string" }, output: { type: "string" }, help: { type: "boolean" },
    ...Object.fromEntries(Object.entries(defaults).map(([key, value]) => [key, { type: "string", default: value }])),
  } })
  if (values.help) {
    console.log(usage)
    return
  }
  if (!values.profile || !values.config || !values.output) throw Error(usage)
  for (const key of Object.keys(defaults)) {
    if (!/^\d+$/.test(values[key]) || !Number.isSafeInteger(Number(values[key])) || Number(values[key]) < 1) {
      throw Error(`--${key} must be a positive integer`)
    }
  }

  const output = resolve(values.output)
  const profile = resolve(values.profile)
  const config = resolve(values.config)
  const fileHash = async path => createHash("sha256").update(await readFile(path)).digest("hex")
  const [profileSha256, configSha256] = await Promise.all([fileHash(profile), fileHash(config)])
  await mkdir(output)
  const manifestPath = join(output, "session.json")
  const tracePath = join(output, "capture.jsonl")
  const terminalPath = join(output, "terminal.jsonl")
  const diagnosticPath = join(output, "capture.stderr.log")
  const args = ["--screen-primary", "--combined-pilot", "--auto-context", "--profile", profile, "--config", config,
    ...["width", "height", "fps", "seconds"].flatMap(key => [`--screen-${key}`, values[key]]),
    "--stride", values.stride, "--max-age-ms", values["max-age-ms"]]
  const manifest = { platform: process.platform, node: process.version, startedAt: new Date().toISOString(),
    profile, profileSha256, config, configSha256, arguments: args }
  await writeJson(manifestPath, { ...manifest, status: "recording" })
  try {
    await recordSession(args, tracePath, terminalPath, diagnosticPath)
    const python = process.platform === "win32" ? "python" : "python3"
    const { stdout } = await exec(python, [script("../docs/validation/set19-replay-readiness/score-screen.py"), tracePath,
      "--stride", values.stride, "--fps", values.fps, "--seconds", values.seconds, "--terminal-timings", terminalPath])
    await writeJson(join(output, "score.json"), JSON.parse(stdout))
    await writeJson(manifestPath, { ...manifest, status: "scored", endedAt: new Date().toISOString() })
    console.log(`Screen pilot score saved to ${join(output, "score.json")}`)
  } catch (error) {
    await writeJson(manifestPath, { ...manifest, status: "failed", endedAt: new Date().toISOString(), error: error.message })
    throw error
  }
}

main().catch(error => {
  console.error(`Set 19 screen pilot: ${error.message}`)
  process.exitCode = 1
})
