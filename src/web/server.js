// HTTP server chỉ đọc cho điện thoại: một trang HTML tĩnh và một API JSON trả về quyết định mới nhất.
// Không có lệnh ghi, không gửi gì tới game. Không dùng thư viện ngoài.
import http from "node:http"
import fs from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

const PUBLIC_DIR = path.join(path.dirname(fileURLToPath(import.meta.url)), "public")
// Quyết định quá tuổi này được đánh dấu cũ để điện thoại không hiển thị như đang chạy.
export const STALE_MS = 5000

const SHOP_FIELDS = (unit) => (unit && typeof unit === "object" ? { id: unit.id ?? null, cost: unit.cost ?? null } : null)

// Chuyển bản ghi của coach thành đúng những gì điện thoại cần. Không trả về log, đường dẫn hay trace.
export function buildStateView(record, now = Date.now()) {
  if (!record) return { ok: false, reason: "chưa có quyết định nào" }
  const ts = Date.parse(record.ts)
  const ageMs = Number.isFinite(ts) ? Math.max(0, now - ts) : null
  const s = record.state ?? {}
  const d = record.decision ?? {}
  return {
    ok: true,
    ts: record.ts,
    ageMs,
    stale: ageMs == null || ageMs > STALE_MS,
    stage: s.stage ?? null,
    level: s.hudLevelUnknown || s.level == null ? null : s.level,
    gold: s.hudGoldUnknown || s.gold == null ? null : s.gold,
    hp: s.hp ?? null,
    shop: Array.isArray(s.shop) ? s.shop.map(SHOP_FIELDS) : [],
    decision: {
      action: d.action ?? null,
      slot: d.slot ?? null,
      score: d.score ?? null,
      unit: d.unit ?? null,
      cost: d.cost ?? null,
    },
    reason: record.reason?.text ?? "",
    latencyMs: record.latencyMs ?? null,
  }
}

function send(res, status, body, headers = {}) {
  res.writeHead(status, {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    ...headers,
  })
  res.end(body)
}

export function createWebServer({ getRecord, now = () => Date.now(), indexPath = path.join(PUBLIC_DIR, "index.html") }) {
  const indexHtml = fs.readFileSync(indexPath)

  return http.createServer((req, res) => {
    if (req.method !== "GET" && req.method !== "HEAD") {
      send(res, 405, "", { Allow: "GET, HEAD" })
      return
    }
    const { pathname } = new URL(req.url, "http://local")
    if (pathname === "/api/state") {
      send(res, 200, JSON.stringify(buildStateView(getRecord(), now())), { "Content-Type": "application/json; charset=utf-8" })
      return
    }
    if (pathname === "/" || pathname === "/index.html") {
      send(res, 200, indexHtml, { "Content-Type": "text/html; charset=utf-8" })
      return
    }
    send(res, 404, "không tìm thấy", { "Content-Type": "text/plain; charset=utf-8" })
  })
}

// Đọc TFT_WEB_PORT và TFT_WEB_HOST. Không đặt cổng thì trả về null (không mở server).
// Mặc định host là 127.0.0.1; đặt TFT_WEB_HOST=0.0.0.0 để điện thoại trong cùng mạng truy cập.
export function parseWebConfig(env = process.env) {
  if (env.TFT_WEB_PORT == null || env.TFT_WEB_PORT === "") return null
  const port = Number(env.TFT_WEB_PORT)
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error(`TFT_WEB_PORT phải là số nguyên từ 1 đến 65535, nhận: ${env.TFT_WEB_PORT}`)
  }
  return { port, host: env.TFT_WEB_HOST || "127.0.0.1" }
}
