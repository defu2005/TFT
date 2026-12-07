import assert from "node:assert/strict"
import { EventEmitter } from "node:events"
import test from "node:test"
import { createLocalVisionClient } from "./localVisionBridge.js"

class FakeWorker extends EventEmitter {
  constructor(respond) {
    super()
    this.killed = false
    this.requests = []
    this.stdout = new EventEmitter()
    this.stderr = new EventEmitter()
    const stdin = new EventEmitter()
    stdin.write = (line, callback) => {
      const request = JSON.parse(line)
      this.requests.push(request)
      respond?.(request, this)
      callback?.()
    }
    stdin.end = () => { this.ended = true }
    this.stdin = stdin
  }

  reply(response) { this.stdout.emit("data", `${JSON.stringify(response)}\n`) }
  kill() { this.killed = true }
}

function frame({ gold = 32, level = 6, skipped = false } = {}) {
  return {
    schema: "tft.local_vision.frame.v1", evidence_kind: "real", unknown_policy: "unknown != 0",
    hudDetected: gold !== null || level !== null, gold, level,
    hudGoldUnknown: gold === null, hudLevelUnknown: level === null, skipped,
  }
}

function response(request, options = {}) {
  const value = frame(options)
  const snapshot = {
    hudDetected: value.hudDetected, gold: value.gold, level: value.level,
    hudGoldUnknown: value.hudGoldUnknown, hudLevelUnknown: value.hudLevelUnknown,
    backend: "local-vision", evidence_kind: "real", unknown_policy: "unknown != 0",
  }
  return { ok: true, id: request.id, frame: value, snapshot }
}

function clientFor(worker) {
  return createLocalVisionClient({ spawnFn: () => worker, bridgePath: "bridge.py" })
}

test("reads a valid frame and preserves both frame metadata and snapshot", async () => {
  const worker = new FakeWorker((request, child) => child.reply(response(request)))
  const client = clientFor(worker)
  const result = await client.readFrame({ imagePath: "frame.png", nowMs: 10, id: "valid" })
  assert.equal(result.gold, 32)
  assert.equal(result.level, 6)
  assert.equal(result.frame.skipped, false)
  assert.equal(result.snapshot.gold, 32)
  assert.deepEqual(worker.requests[0], { image_path: "frame.png", now_ms: 10, id: "valid" })
  client.close()
})

test("returns a skipped cached frame", async () => {
  const worker = new FakeWorker((request, child) => child.reply(response(request, { skipped: true })))
  const result = await clientFor(worker).readFrame({ imageBase64: "abc" })
  assert.equal(result.frame.skipped, true)
  assert.equal(result.gold, 32)
})

test("blank frame keeps gold and level unknown", async () => {
  const worker = new FakeWorker((request, child) => child.reply(response(request, { gold: null, level: null })))
  const result = await clientFor(worker).readFrame({ imageBase64: "abc" })
  assert.equal(result.gold, null)
  assert.equal(result.level, null)
  assert.equal(result.hudGoldUnknown, true)
  assert.equal(result.hudLevelUnknown, true)
})

test("reset uses the bridge reset request and resolves on its acknowledgement", async () => {
  const worker = new FakeWorker((request, child) => child.reply({ ok: true, id: request.id, reset: true }))
  const client = clientFor(worker)
  await client.reset()
  assert.equal(worker.requests[0].reset, true)
  client.close()
})

test("malformed output rejects the outstanding request and future requests", async () => {
  const worker = new FakeWorker((request, child) => child.stdout.emit("data", "not-json\n"))
  const client = clientFor(worker)
  await assert.rejects(client.readFrame({ imagePath: "frame.png" }), /malformed JSON/)
  await assert.rejects(client.readFrame({ imagePath: "frame.png" }), /closed/)
  assert.equal(worker.killed, true)
})

test("close kills worker, ends stdin, and rejects pending promises", async () => {
  const worker = new FakeWorker()
  const client = clientFor(worker)
  const pending = client.readFrame({ imagePath: "frame.png" })
  client.close()
  await assert.rejects(pending, /closed/)
  assert.equal(worker.ended, true)
  assert.equal(worker.killed, true)
  client.close()
})

test("validates evidenceKind, readFrame inputs, nowMs, and request ids without dangling promises", async () => {
  assert.throws(() => createLocalVisionClient({ evidenceKind: "guessed", spawnFn: () => new FakeWorker() }), TypeError)
  const worker = new FakeWorker()
  const client = clientFor(worker)
  await assert.rejects(client.readFrame({}), TypeError)
  await assert.rejects(client.readFrame({ imagePath: "a.png", imageBase64: "b" }), TypeError)
  await assert.rejects(client.readFrame({ imagePath: "a.png", nowMs: Number.NaN }), TypeError)
  await assert.rejects(client.readFrame({ imagePath: "a.png", nowMs: Number.POSITIVE_INFINITY }), TypeError)
  await assert.rejects(client.readFrame({ imagePath: "a.png", nowMs: "10" }), TypeError)
  await assert.rejects(client.readFrame({ imagePath: "a.png", id: { bad: true } }), TypeError)
  await assert.rejects(client.readFrame({ imagePath: "a.png", id: "" }), TypeError)

  const p0 = client.readFrame({ imagePath: "zero.png", nowMs: 0, id: "z0" })
  worker.reply(response({ id: "z0" }, { gold: 7, level: 3 }))
  assert.equal((await p0).gold, 7)

  const p1 = client.readFrame({ imagePath: "first.png", id: "dup" })
  await assert.rejects(client.readFrame({ imagePath: "second.png", id: "dup" }), /Duplicate/)

  const p2 = client.readFrame({ imagePath: "third.png", id: 2 })
  worker.reply(response({ id: 2 }, { gold: 50, level: 7 }))
  worker.reply(response({ id: "dup" }, { gold: 12, level: 5 }))

  const [r1, r2] = await Promise.all([p1, p2])
  assert.equal(r1.gold, 12)
  assert.equal(r2.gold, 50)
  client.close()
})

test("reassembles chunked stdout frames, drains stdout before close, and handles stdin/worker errors", async () => {
  const worker = new FakeWorker()
  const client = clientFor(worker)
  const req1 = client.readFrame({ imagePath: "chunked.png", id: "c1" })
  const full = `${JSON.stringify(response({ id: "c1" }, { gold: 19, level: 4 }))}\n`
  worker.stdout.emit("data", full.slice(0, 20))
  worker.stdout.emit("data", full.slice(20))
  const res1 = await req1
  assert.equal(res1.gold, 19)

  // exit before stdout finishes draining still resolves reqDrain and rejects reqUnanswered on close
  const reqDrain = client.readFrame({ imagePath: "drain.png", id: "d1" })
  const reqUnanswered = client.readFrame({ imagePath: "boom.png", id: "c2" })
  worker.emit("exit", 1, null)
  worker.reply(response({ id: "d1" }, { gold: 25, level: 5 }))
  assert.equal((await reqDrain).gold, 25)
  worker.stderr.emit("data", "pillow missing\n")
  worker.emit("close", 1, null)
  await assert.rejects(reqUnanswered, /pillow missing/)

  const workerStdinErr = new FakeWorker()
  const clientStdinErr = clientFor(workerStdinErr)
  const reqStdin = clientStdinErr.readFrame({ imagePath: "pipe.png", id: "p1" })
  workerStdinErr.stdin.emit("error", new Error("EPIPE"))
  await assert.rejects(reqStdin, /stdin error: EPIPE/)
  assert.equal(workerStdinErr.killed, true)

  const workerErr = new FakeWorker()
  const clientErr = clientFor(workerErr)
  const reqErr = clientErr.readFrame({ imagePath: "err.png", id: "c3" })
  workerErr.emit("error", new Error("ENOENT"))
  await assert.rejects(reqErr, /ENOENT/)
})

test("rejects unknown!=0 violations, ok:false errors, malformed reset, and unknown response id", async () => {
  const worker = new FakeWorker()
  const client = clientFor(worker)

  const pCoercedNull = client.readFrame({ imagePath: "a.png", id: "u1" })
  const badResp1 = response({ id: "u1" }, { gold: null, level: 5 })
  badResp1.frame.hudGoldUnknown = false
  worker.reply(badResp1)
  await assert.rejects(pCoercedNull, /malformed frame/)

  const pCoercedZero = client.readFrame({ imagePath: "b.png", id: "u2" })
  const badResp2 = response({ id: "u2" }, { gold: 0, level: 5 })
  badResp2.snapshot.hudGoldUnknown = true
  worker.reply(badResp2)
  await assert.rejects(pCoercedZero, /malformed frame/)

  const pBridgeErr = client.readFrame({ imagePath: "c.png", id: "u3" })
  worker.reply({ ok: false, id: "u3", error: "bad base64" })
  await assert.rejects(pBridgeErr, /bad base64/)

  const pResetBad = client.reset()
  const resetReq = worker.requests.at(-1)
  worker.reply({ ok: true, id: resetReq.id, reset: false })
  await assert.rejects(pResetBad, /malformed reset/)

  const pInFlight = client.readFrame({ imagePath: "d.png", id: "u4" })
  worker.reply({ ok: true, id: "never-sent" })
  await assert.rejects(pInFlight, /unknown request id/)
  assert.equal(worker.killed, true)
})
