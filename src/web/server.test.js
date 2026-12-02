import { test } from "node:test"
import assert from "node:assert/strict"
import http from "node:http"
import { buildStateView, createWebServer, parseWebConfig, STALE_MS } from "./server.js"

const NOW = Date.parse("2026-11-26T10:00:00.000Z")

function record(overrides = {}) {
  return {
    ts: new Date(NOW - 1000).toISOString(),
    state: { gold: 30, level: 6, hp: 80, stage: 3, shop: [{ id: "Jinx", cost: 2 }, null], hudGoldUnknown: false, hudLevelUnknown: false },
    decision: { action: "buy", slot: 0, score: 0.9, unit: "Jinx", cost: 2 },
    reason: { text: "Mua Jinx" },
    latencyMs: 12,
    ...overrides,
  }
}

function request(server, { method = "GET", path = "/" } = {}) {
  return new Promise((resolve, reject) => {
    const { port } = server.address()
    const req = http.request({ host: "127.0.0.1", port, method, path }, (res) => {
      let body = ""
      res.setEncoding("utf8")
      res.on("data", (c) => (body += c))
      res.on("end", () => resolve({ status: res.statusCode, headers: res.headers, body }))
    })
    req.on("error", reject)
    req.end()
  })
}

async function withServer(getRecord, fn) {
  const server = createWebServer({ getRecord, now: () => NOW })
  await new Promise((r) => server.listen(0, "127.0.0.1", r))
  try {
    await fn(server)
  } finally {
    await new Promise((r) => server.close(r))
  }
}

test("buildStateView: chưa có bản ghi", () => {
  assert.deepEqual(buildStateView(null, NOW), { ok: false, reason: "chưa có quyết định nào" })
})

test("buildStateView: trả đúng trường điện thoại cần, không lộ log", () => {
  const v = buildStateView(record(), NOW)
  assert.equal(v.ok, true)
  assert.equal(v.gold, 30)
  assert.equal(v.level, 6)
  assert.equal(v.hp, 80)
  assert.equal(v.stage, 3)
  assert.equal(v.reason, "Mua Jinx")
  assert.equal(v.ageMs, 1000)
  assert.equal(v.stale, false)
  assert.deepEqual(v.shop, [{ id: "Jinx", cost: 2 }, null])
  assert.equal("state" in v, false)
  assert.equal("stateHash" in v, false)
})

test("buildStateView: gold và level là null khi HUD không đọc được", () => {
  const v = buildStateView(record({ state: { gold: 30, level: 6, hp: 80, stage: 3, shop: [], hudGoldUnknown: true, hudLevelUnknown: true } }), NOW)
  assert.equal(v.gold, null)
  assert.equal(v.level, null)
})

test("buildStateView: đánh dấu cũ khi quá STALE_MS", () => {
  const old = record({ ts: new Date(NOW - STALE_MS - 1).toISOString() })
  assert.equal(buildStateView(old, NOW).stale, true)
  const fresh = record({ ts: new Date(NOW - STALE_MS).toISOString() })
  assert.equal(buildStateView(fresh, NOW).stale, false)
})

test("buildStateView: ts không hợp lệ thì coi là cũ", () => {
  const v = buildStateView(record({ ts: "không phải ngày" }), NOW)
  assert.equal(v.ageMs, null)
  assert.equal(v.stale, true)
})

test("server: /api/state trả JSON với Cache-Control no-store", async () => {
  await withServer(() => record(), async (server) => {
    const res = await request(server, { path: "/api/state" })
    assert.equal(res.status, 200)
    assert.match(res.headers["content-type"], /application\/json/)
    assert.equal(res.headers["cache-control"], "no-store")
    const body = JSON.parse(res.body)
    assert.equal(body.ok, true)
    assert.equal(body.gold, 30)
  })
})

test("server: /api/state khi chưa có bản ghi", async () => {
  await withServer(() => null, async (server) => {
    const body = JSON.parse((await request(server, { path: "/api/state" })).body)
    assert.equal(body.ok, false)
  })
})

test("server: / trả HTML có meta viewport", async () => {
  await withServer(() => null, async (server) => {
    const res = await request(server, { path: "/" })
    assert.equal(res.status, 200)
    assert.match(res.headers["content-type"], /text\/html/)
    assert.match(res.body, /name="viewport"/)
    assert.match(res.body, /width=device-width/)
  })
})

test("server: /index.html cũng trả trang", async () => {
  await withServer(() => null, async (server) => {
    assert.equal((await request(server, { path: "/index.html" })).status, 200)
  })
})

test("server: đường dẫn lạ trả 404", async () => {
  await withServer(() => null, async (server) => {
    assert.equal((await request(server, { path: "/khong-co" })).status, 404)
  })
})

test("server: POST bị từ chối với 405", async () => {
  await withServer(() => record(), async (server) => {
    const res = await request(server, { method: "POST", path: "/api/state" })
    assert.equal(res.status, 405)
    assert.equal(res.headers["allow"], "GET, HEAD")
  })
})

test("parseWebConfig: không đặt TFT_WEB_PORT thì null", () => {
  assert.equal(parseWebConfig({}), null)
  assert.equal(parseWebConfig({ TFT_WEB_PORT: "" }), null)
})

test("parseWebConfig: host mặc định là 127.0.0.1", () => {
  assert.deepEqual(parseWebConfig({ TFT_WEB_PORT: "8080" }), { port: 8080, host: "127.0.0.1" })
  assert.deepEqual(parseWebConfig({ TFT_WEB_PORT: "8080", TFT_WEB_HOST: "0.0.0.0" }), { port: 8080, host: "0.0.0.0" })
})

test("parseWebConfig: cổng sai thì ném lỗi", () => {
  for (const bad of ["abc", "0", "65536", "1.5", "-1"]) {
    assert.throws(() => parseWebConfig({ TFT_WEB_PORT: bad }), /TFT_WEB_PORT/, bad)
  }
})
