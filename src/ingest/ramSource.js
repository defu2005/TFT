import fs from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..")
const DEFAULT_STATE_FILE = path.join(ROOT, "captures", "ram-state.json")
const RAM_STATE_MAX_AGE_MS = 5000

/**
 * Tạo nguồn dữ liệu đọc từ RAM.
 * Dữ liệu được probe-ram.py cập nhật liên tục vào captures/ram-state.json.
 */
export function ramSource(statePath = DEFAULT_STATE_FILE) {
  return {
    kind: "ram",
    read: async () => {
      // Mọi trường không đọc được đều là null, không phải số mặc định: coach đánh dấu và không suy ra gì từ đó.
      if (!fs.existsSync(statePath)) {
        return {
          level: null,
          gold: null,
          hp: null,
          stage: null,
          shop: null,
          target: null,
          missing: ["ram-state-file-not-found"],
        }
      }

      try {
        const text = fs.readFileSync(statePath, "utf8")
        const data = JSON.parse(text)
        const missing = []
        // Chỉ số hữu hạn mới là giá trị; "abc", "", true, [] đều là chưa biết (null), không phải 0 hay 1.
        const value = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null)

        // probe-ram.py ghi ts bằng giây (time.time()); fixture và các bản cũ có thể ghi mili giây. Chuẩn hoá về ms.
        const tsRaw = typeof data.ts === "number" ? data.ts : NaN
        const tsMs = Number.isFinite(tsRaw) && tsRaw > 0 ? (tsRaw < 1e12 ? tsRaw * 1000 : tsRaw) : null
        // Thời điểm ở tương lai (quá 5 s) cũng coi là hỏng, không được lấy làm mới mãi.
        const age = tsMs == null ? NaN : Date.now() - tsMs
        const stale = tsMs == null || !(age >= -RAM_STATE_MAX_AGE_MS && age <= RAM_STATE_MAX_AGE_MS)
        if (stale) missing.push("ram-state-stale")
        // Lỗi do probe ghi (game chưa chạy, offset cũ...) được báo như lỗi nguồn ram-*.
        if (data.error) missing.push(`ram-${data.error}`)

        // Số liệu cũ hoặc không rõ thời điểm không được dùng: coi như chưa biết.
        const fresh = (v) => (stale ? null : v)
        const gold = fresh(value(data.gold))
        const level = fresh(value(data.level))
        const hp = fresh(value(data.hp))
        const stage = fresh(value(data.stage))
        if (gold == null) missing.push("gold")
        if (level == null) missing.push("level")
        if (hp == null) missing.push("hp")
        if (stage == null) missing.push("stage")
        const shopFresh = !stale && Array.isArray(data.shop) ? data.shop : null
        if (!Array.isArray(shopFresh) || shopFresh.every(s => s === null)) missing.push("shop")

        return {
          gold,
          level,
          hp,
          stage,
          shop: shopFresh,
          target: data.target ?? null,
          missing,
          ts: data.ts,
        }
      } catch (err) {
        return {
          level: null,
          gold: null,
          hp: null,
          stage: null,
          shop: null,
          target: null,
          missing: [`ram-read-error: ${err.message}`],
        }
      }
    },
  }
}
