/** Drive the pinned producer's one-card gate without starting its capture worker. */
import assert from "node:assert/strict"
import { execFileSync, spawn } from "node:child_process"
import { once } from "node:events"
import fs from "node:fs"
import path from "node:path"
import { pathToFileURL } from "node:url"
import { setTimeout as delay } from "node:timers/promises"

const pin = "f70c4f61995e94f7b97f17e605ddc12696d522c2"
const [producerRoot, out] = process.argv.slice(2).map(value => path.resolve(value))
assert.ok(producerRoot && out, "usage: node produce_external_fixture.mjs PRODUCER_ROOT NEW_OUTPUT")
const git = (...args) => execFileSync("git", ["-C", producerRoot, ...args], { encoding: "utf8" }).trim()
assert.equal(git("rev-parse", "HEAD"), pin)
assert.equal(git("status", "--porcelain", "--", "scripts", "src"), "", "producer source must be clean")
const { buySmoke } = await import(pathToFileURL(path.join(producerRoot, "scripts/produce-set19-buy-smoke.js")))
const { createHudRollDecider } = await import(pathToFileURL(path.join(producerRoot, "src/replay/realtimeReplay.js")))
const config = JSON.parse(fs.readFileSync(path.join(producerRoot, "src/data/fixtures/set19-live-roll/config.json")))
const frame = JSON.parse(fs.readFileSync(new URL("./external-buy-fixture.json", import.meta.url)))
fs.mkdirSync(out)
const timings = path.join(out, "renderer.jsonl")
const renderer = spawn(process.execPath, [path.join(producerRoot, "scripts/show-set19-suggestions.js"),
  "--live-clock", "--timings", timings], { stdio: ["pipe", "ignore", "inherit"] })
const exited = once(renderer, "exit")
renderer.stdin.on("error", error => { renderer.kill(); console.error(error.message) })

try {
  // Start the real renderer before issuing the fixture card so startup does
  // not consume its 250 ms TTL.
  const startupDeadline = Date.now() + 5000
  while (!fs.existsSync(timings) && renderer.exitCode === null && Date.now() < startupDeadline) await delay(5)
  assert.ok(fs.existsSync(timings), "renderer did not start")
  const rows = []
  const gate = buySmoke({
    mode: "fixture", decide: createHudRollDecider({ ...config, rollContext: {}, purchaseMode: "visible_bench" }),
    render: card => renderer.stdin.write(JSON.stringify(card) + "\n"),
    send: events => rows.push(...events),
  })
  gate.arm()
  gate.frame(frame)
  while (!gate.outcome && !gate.released && renderer.exitCode === null) {
    assert.ok(Date.now() < startupDeadline + 1000, "ack timed out")
    const contents = fs.readFileSync(timings, "utf8")
    if (contents.endsWith("\n")) gate.ack(JSON.parse(contents))
    gate.tick()
    if (!gate.released) await delay(5)
  }
  assert.ok(gate.released, gate.outcome ?? "renderer exited before ack")
  assert.deepEqual(rows.map(row => row.type), ["hud", "suggestion"])
  // Preserve the gate's emitted prefix verbatim. The isolated runner consumes
  // this checkpoint; it does not reinterpret the fixture CLI's EOF withdrawal.
  fs.writeFileSync(path.join(out, "events.jsonl"), rows.map(row => JSON.stringify(row) + "\n").join(""))
  fs.writeFileSync(path.join(out, "manifest.json"), JSON.stringify({
    schemaVersion: "tft.buy.producer-checkpoint.v1", source: "replay", captureSource: "synthetic",
    live: "NOT_RUN", producerSha: pin, checkpoint: "renderer_ack_open",
  }, null, 2) + "\n")
} finally {
  renderer.stdin.end()
  const [exit] = await exited
  assert.equal(exit, 0, "renderer failed")
}
