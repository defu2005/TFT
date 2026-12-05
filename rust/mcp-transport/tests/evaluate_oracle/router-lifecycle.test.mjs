import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { createInterface } from "node:readline"
import { test } from "node:test"
import { setTimeout as delay } from "node:timers/promises"
import { fileURLToPath } from "node:url"

const router = fileURLToPath(new URL("./router.mjs", import.meta.url))
const stub = fileURLToPath(new URL("./lifecycle-stub.mjs", import.meta.url))

function pid(dir, name) {
  const path = join(dir, `${name}.pid`)
  return existsSync(path) ? Number(readFileSync(path, "utf8")) : null
}

async function waitFor(predicate, description) {
  const deadline = Date.now() + 8000
  while (!predicate()) {
    assert.ok(Date.now() < deadline, `timed out waiting for ${description}`)
    await delay(15)
  }
}

function start(t, options = {}) {
  const dir = mkdtempSync(join(tmpdir(), "tft-router-lifecycle-"))
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !/^TFT_/i.test(key)))
  const child = spawn(process.execPath, [router], {
    stdio: ["pipe", "pipe", "pipe"],
    env: {
      ...env, TFT_SOURCE: "replay", TFT_TEST_NODE_ENTRY: stub, TFT_TEST_TRACE_ENTRY: stub,
      TFT_TEST_PID_DIR: dir, TFT_TEST_REQUEST_MS: "1500", TFT_TEST_DRAIN_MS: "400", ...options,
    },
  })
  child.stdin.on("error", () => {})
  const closed = new Promise(resolve => child.once("close", resolve))
  const frames = []
  let stderr = ""
  let complete = false
  child.stderr.setEncoding("utf8").on("data", text => { stderr += text })
  createInterface({ input: child.stdout }).on("line", line => frames.push(JSON.parse(line)))
  t.after(async () => {
    if (!complete) {
      child.kill("SIGKILL")
      for (const name of ["node", "trace"]) {
        const owned = pid(dir, name)
        if (owned) try { process.kill(owned, "SIGKILL") } catch {}
      }
      await closed
    }
    rmSync(dir, { recursive: true, force: true })
  })

  async function assertExited(names, code) {
    await waitFor(() => child.exitCode !== null || child.signalCode !== null, "router exit")
    // Check PIDs before waiting for close. An orphan can keep inherited pipes open.
    for (const name of names) {
      const owned = pid(dir, name)
      assert.ok(owned, `missing PID for ${name}`)
      assert.throws(() => process.kill(owned, 0), { code: "ESRCH" }, `${name} child still running`)
    }
    assert.equal(await closed, code, stderr)
    complete = true
  }

  return {
    send(id, method, params) {
      child.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n")
    },
    frames,
    async waitForResponse(id) {
      await waitFor(() => frames.some(frame => frame.id === id), `response ${id}`)
    },
    async waitForMarker(name) {
      await waitFor(() => existsSync(join(dir, name)), name)
    },
    async finish(names) {
      child.stdin.end()
      await assertExited(names, 0)
    },
    async stopWithSignal(signal, code) {
      assert.ok(child.kill(signal), `could not send ${signal} to router PID`)
      await assertExited(["trace", "node"], code)
    },
    get stderr() { return stderr },
  }
}

function requestError(id, message) {
  return { jsonrpc: "2.0", id, error: { code: -32603, message } }
}

function expectedNodeResult(id) {
  return { jsonrpc: "2.0", id, result: { content: [{ type: "text", text: "Node lifecycle stub" }] } }
}

const evaluate = {
  name: "tft_evaluate_state", arguments: { level: 7, gold: 20, hp: 80, stage: 4 },
}

test("Node closes with pending requests and responds once per ID with an error", async t => {
  const session = start(t, { TFT_TEST_REQUEST_MS: "10000" })
  session.send("held", "test/hold")
  await session.waitForMarker("node-holding")
  session.send("close", "test/close")
  await session.waitForResponse("close")
  session.send("after", "ping")
  await session.waitForResponse("after")
  await session.finish(["node"])
  assert.deepEqual(session.frames, ["held", "close", "after"].map(id => requestError(id, "Node backend closed")))
})

test("Node timeout returns once and discards a late backend response", async t => {
  const session = start(t)
  session.send(12, "test/hold")
  await session.waitForMarker("node-holding")
  await session.waitForResponse(12)
  session.send(13, "test/release")
  await session.waitForResponse(13)
  await session.finish(["node"])
  assert.deepEqual(session.frames, [requestError(12, "Node backend timed out"), expectedNodeResult(13)])
})

for (const mode of ["close", "hang"]) {
  test(`a Rust CLI that will ${mode} is reaped and uses Node fallback once`, async t => {
    const session = start(t, { TFT_TEST_TRACE_MODE: mode })
    session.send("evaluate", "tools/call", evaluate)
    await session.waitForResponse("evaluate")
    await session.finish(["node", "trace"])
    assert.match(session.stderr, /adapter failed, using Node "evaluate"/)
    assert.deepEqual(session.frames, [expectedNodeResult("evaluate")])
  })
}

test("client EOF cancels both pending backends after the drain deadline", async t => {
  const session = start(t, { TFT_TEST_REQUEST_MS: "10000" })
  session.send("held", "test/hold")
  session.send("evaluate", "tools/call", evaluate)
  await session.waitForMarker("node-holding")
  await session.waitForMarker("trace.pid")
  await session.finish(["node", "trace"])
  assert.deepEqual(session.frames, ["held", "evaluate"].map(id => requestError(id, "Router input closed before response")))
  assert.doesNotMatch(session.stderr, /using Node/)
})


for (const [signal, code] of [["SIGTERM", 143], ["SIGINT", 130]]) {
  test(`${signal} sent to the router PID cancels requests and reaps both children`, {
    skip: process.platform === "win32" && "Windows PID signals do not exercise POSIX signal handlers",
  }, async t => {
    const session = start(t, { TFT_TEST_REQUEST_MS: "10000" })
    session.send("held", "test/hold")
    session.send("evaluate", "tools/call", evaluate)
    await session.waitForMarker("node-holding")
    await session.waitForMarker("trace.pid")
    await session.stopWithSignal(signal, code)
    assert.deepEqual(session.frames, ["held", "evaluate"].map(id => requestError(id, `Router received ${signal}`)))
    assert.doesNotMatch(session.stderr, /using Node/)
  })
}
