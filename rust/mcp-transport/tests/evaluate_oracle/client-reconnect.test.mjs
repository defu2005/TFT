import assert from "node:assert/strict"
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { test } from "node:test"
import { setTimeout as delay } from "node:timers/promises"
import { fileURLToPath } from "node:url"
import { Client } from "@modelcontextprotocol/sdk/client/index.js"
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js"
import { CallToolResultSchema, ErrorCode } from "@modelcontextprotocol/sdk/types.js"

const root = fileURLToPath(new URL("../../../../", import.meta.url))
const router = fileURLToPath(new URL("./router.mjs", import.meta.url))
const oracle = fileURLToPath(new URL("./reconnect-oracle.mjs", import.meta.url))
const sdkPackage = new URL("../../../../node_modules/@modelcontextprotocol/sdk/package.json", import.meta.url)
const timeout = { timeout: 8000 }

function connection(dir, log) {
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !/^TFT_/i.test(key)))
  const transport = new StdioClientTransport({
    command: process.execPath, args: [router], cwd: root, stderr: "pipe",
    env: { ...env, TFT_SOURCE: "replay", TFT_LOG: join(dir, "decisions.jsonl"), TFT_INTERVAL_MS: "60000",
      TFT_TEST_NODE_ENTRY: oracle, TFT_RECONNECT_PROBE_LOG: log, TFT_TEST_REQUEST_MS: "1800",
      TFT_TEST_DRAIN_MS: "400", TFT_TEST_NODE_RECOVERY_GRACE_MS: "400" },
  })
  const client = new Client({ name: "e2e", version: "0.0.0" })
  const sent = []
  const received = []
  const send = transport.send.bind(transport)
  transport.send = frame => {
    sent.push(structuredClone(frame))
    return send(frame)
  }
  transport.onmessage = frame => received.push(structuredClone(frame))
  let closures = 0
  client.onclose = () => { closures++ }
  transport.stderr?.resume()
  return { client, transport, sent, received, closures: () => closures }
}

function executions(log) {
  if (!existsSync(log)) return []
  return readFileSync(log, "utf8").split("\n").slice(0, -1).map(JSON.parse)
}

async function computed(log, gold) {
  const deadline = performance.now() + timeout.timeout
  for (;;) {
    const execution = executions(log).find(entry => entry.gold === gold)
    if (execution) return execution
    assert.ok(performance.now() < deadline, `oracle did not compute gold=${gold}`)
    await delay(15)
  }
}

function interest(client, gold, signal) {
  return client.callTool({ name: "tft_interest", arguments: { gold } }, CallToolResultSchema, { ...timeout, signal })
}

function wire(connection) {
  return connection.sent.map(({ method, id }) => [method, id ?? null])
}

test("SDK reconnect opens a fresh stdio session without replaying an unknown result", async t => {
  assert.equal(JSON.parse(readFileSync(sdkPackage, "utf8")).version, "1.32.2")
  const dir = mkdtempSync(join(tmpdir(), "tft-client-reconnect-"))
  const log = join(dir, "oracle.jsonl")
  const old = connection(dir, log)
  const fresh = connection(dir, log)
  t.after(async () => {
    await Promise.all([old.client.close(), fresh.client.close()])
    rmSync(dir, { recursive: true, force: true })
  })

  await old.client.connect(old.transport, timeout)
  const oldRouterPid = old.transport.pid
  let active = old.client
  const dispatch = async operation => {
    if (!active) throw new Error("client admission paused")
    return operation(active)
  }
  const cancel = new AbortController()
  const started = performance.now()
  const cancelled = assert.rejects(dispatch(client => interest(client, 71, cancel.signal)), /probe cancel/)
  const first = await computed(log, 71)
  cancel.abort(new Error("probe cancel"))
  await cancelled

  // Give the peer request a later deadline so Node retirement interrupts its reply.
  await delay(Math.max(0, started + 1250 - performance.now()))
  const pending = dispatch(client => interest(client, 82)).then(
    result => ({ status: "completed", result }),
    error => {
      active = null
      return { status: "unknown", code: error.code, message: error.message }
    },
  )
  const peer = await computed(log, 82)
  assert.equal(peer.pid, first.pid)
  const outcome = await pending
  assert.equal(outcome.status, "unknown")
  assert.equal(outcome.code, ErrorCode.InternalError)
  assert.match(outcome.message, /Node backend closed/)
  assert.equal(old.closures(), 0, "a Node failure leaves the SDK transport open")

  const oldWireCount = old.sent.length
  await assert.rejects(dispatch(client => interest(client, 82)), /admission paused/)
  assert.equal(old.sent.length, oldWireCount)
  await old.client.close()
  assert.equal(old.closures(), 1)
  assert.throws(() => process.kill(oldRouterPid, 0), { code: "ESRCH" })

  const handshake = fresh.client.connect(fresh.transport, timeout)
  await assert.rejects(dispatch(client => interest(client, 82)), /admission paused/)
  await handshake
  active = fresh.client
  assert.equal(fresh.sent[0].params.protocolVersion, "2025-11-25")
  assert.equal(fresh.received.find(frame => frame.id === 0)?.result?.protocolVersion, "2025-11-25")
  assert.deepEqual(wire(fresh), [["initialize", 0], ["notifications/initialized", null]])

  assert.deepEqual(await dispatch(client => client.ping(timeout)), {})
  const result = await dispatch(client => interest(client, 34))
  assert.equal(JSON.parse(result.content[0].text).interest, 3)
  assert.deepEqual(wire(fresh), [["initialize", 0], ["notifications/initialized", null], ["ping", 1], ["tools/call", 2]])
  assert.equal(fresh.sent[3].params.arguments.gold, 34)
  const audit = executions(log)
  assert.deepEqual(audit.map(entry => entry.gold), [71, 82, 34])
  assert.notEqual(audit[2].pid, peer.pid)
  t.diagnostic(JSON.stringify({ outcome, old: wire(old), fresh: wire(fresh), oracle: audit }))
})
