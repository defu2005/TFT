# Orchestrator Handoff Snapshot (`defu2005/TFT`)

> Tài liệu bàn giao chuẩn theo hợp đồng trong [`docs/agents/handoff.md`](../agents/handoff.md#hợp-đồng-bàn-giao-orchestrator-orchestrator-handoff-contract).
> Mọi orchestrator (Antigravity, Claude Code, Codex, Cursor, Gemini CLI, ChatGPT Web, hoặc người điều phối) đều có thể đọc và tiếp quản ngay mà không cần lịch sử phiên chat cũ.

## 1. Metadata

- **Cập nhật lần cuối:** `2026-12-07T22:54:00+07:00`
- **Commit `master` đã xác minh:** `65efbe4c` (sau PR #150 `a25638d6`, #151 `b9461a2c`, #152 `7f4d2b92`)
- **Trạng thái tổng:** **Waves 4–13 (`W4-01` đến `W13-01`) ĐÃ XONG (`done`)** trên [`docs/autonomous-backlog.json`](../autonomous-backlog.json). Chuyển sang **Wave 14** (hoàn thiện sản phẩm cuối & điều phối song song).
- **Repo mục tiêu:** `https://github.com/defu2005/TFT`
- **Local monorepo worktree chuẩn:** `C:\Users\defu\Projects\tft-coach-monorepo` (tạo nhánh tính năng sạch từ `origin/master`; xóa nhánh tạm sau khi squash-merge)
- **Vùng CẤM TUYỆT ĐỐI KHÔNG CHẠM:** `c:\Users\defu\Projects\tft-coach` (nhánh `codex/ram-region-errors`) và `native-combat/contracts/v1/*`

---

## 2. Resource Pool & Execution Channels

1. **7-Seat Codex Cloud Fleet (`~/.codex-seats/{B1..B5,P1..P2}`):**
   - Dùng `codex --cloud` qua **Windows ConPTY** (`tools/swarm-factory/cloud_dispatcher.py --transport conpty-cloud --concurrency <= 50 --launch-timeout-s 45 --settle-s 10`, không truyền `-c model_reasoning_effort` và ngắt PTY ngay sau khi lấy `session_id` để tránh idle timeout). Đã kiểm chứng `50/50` luồng đồng thời trong `29.95s`.
2. **Local GPT Web Gateway (`http://127.0.0.1:3030` + `tools/swarm-factory/web_gateway_client.py`):**
   - ChatGPT Web miễn phí không giới hạn, hỗ trợ `instant` / `standard` / `extended` / `extra_high` và bật trực tiếp plugin **GitHub (`defu2005/TFT`) + Google Drive (`TFT-Evidence`)** qua `tools: ["github", "google_drive"]`.
3. **2× Tài khoản Google AI Pro (10 TB Drive + 2× Colab Pro)** và **OmniRoute (`http://127.0.0.1:20128`)**:
   - Dùng OmniRoute tiết kiệm/có chủ đích cho review và tác vụ dev cần LLM; ưu tiên GPT Web + Codex Cloud cho khối lượng lớn.

---

## 3. Backlog Snapshot (Đã hoàn thành `W4-01` → `W13-01`)

- **`W4-01` – `W8-03`:** `done` (HUD OCR, Chat Worker, Vodka/VOD intake, C++20 `native-combat` Order-0 `A01-A05`, `119` entries `labels_set19.manifest.json`).
- **`W9-01` & `W9-02`:** `done` (Colab Set 19 calibration trong `checkpoints/set19-vo5bld3l` + OCR stress matrix + Set 19 lexicon disambiguation).
- **`W10-01`:** `done` — Gate G1 thật (`manifests/evidence/gate-g1-receipt.v1.json`: `58/64 = 90.625%`, `unknown_coercion = 0`) + `manifests/evidence/set19-ocr-threshold.v1.json` (`threshold = 60`, `bal_acc = 0.986`) + đã wire Order-1 `A06-A10` trong `native-combat/CMakeLists.txt`.
- **`W11-01` & `W12-01`:** `done` (Rust parity `vision-core`/`decision-core`/`economy-sim`/`mcp-transport` + Windows Live Coach hardening & SingleInstanceLock).
- **`W13-01`:** `done` — Custom low-latency Local Vision pipeline (`< 15ms/frame`, không phụ thuộc Tesseract): đã qua **blind holdout Gate G1** trên `64` frame thật tại [`manifests/evidence/local-vision-gate-g1-receipt.v1.json`](../../manifests/evidence/local-vision-gate-g1-receipt.v1.json) (`decision: PASS`, `59/64 = 92.19%`, `unknown_coercion = 0`, `p50_ms = 1.705`, `p95_ms = 3.109`, `p99_ms = 3.494`, `zero_subprocess_verified = true`).

---

## 4. Google Drive External State (`MyDrive/TFT-Evidence`, verified live)

| Tài nguyên Drive | Drive ID | Trạng thái live gần nhất |
|---|---|---|
| Root `TFT-Evidence` | `1FH94bDx0D9dPvcdd627iQt8I8IMb7VG8` | Hoạt động |
| `holdout-sealed/` | `1Oivt02HmBXE4fBcX3w4NrrCp45gvio78` | **`29` `.mp4` thật** (xác minh live qua GPT Web Gateway `google_drive`, đang tiếp tục mở rộng về `50+`) |
| `checkpoints/` | `1vBQHbFBnelx9gj_aUobQ4lGcrg9jgI9t` | Chứa `set19-vo5bld3l` (`10abInGpjtpiCcwJtENjNEulFNnghGbKW`) |
| `manifests/` | `1msALy3V10ZC_XlQQU32gn5YoIDT9CRNN` | `holdout-sealed.manifest.json`, `ocr-crops.manifest.json` |
| `labels/` | `13aONAdJBgELivdjeCECX4v4B-yiy42mj` | `all_ground_truth.json`, `labels_set19.manifest.json` |

---

## 5. Wave 14 — Việc còn lại tới bản phát hành sản phẩm

1. **Hợp nhất Swarm Factory (PR #153, nhánh `feat/swarm-factory-v1`, SHA `b95cab24`):**
   - Đã xanh 100% CI checks; xử lý nốt các comment mới của CodeRabbit trên `b95cab24` rồi `squash`-merge vào `master`.
2. **Đóng gói & nghiệm thu end-to-end Windows Coach + Local Vision (`W14-01`):**
   - Kiểm thử luồng đầy đủ trên Windows (`tools/windows-coach/` + `packages/local-vision/` + `src/coach/` + Rust MCP server) và tài liệu cài đặt/vận hành người dùng cuối.
3. **Mở rộng `native-combat/` & `holdout-sealed` (`W14-02`):**
   - Thiết kế & triển khai Order-2 (`a11..a15`) sau khi A06–A10 đã wire ổn định, đồng thời tiếp tục đồng bộ manifest khi `holdout-sealed/` (`29` -> `>= 50` `.mp4`) tăng thêm trên Drive.

---

## 6. Guardrails

- **Evidence discipline:** `synthetic != real`, `unknown` tuyệt đối không ép thành `0`, `candidate != verified`.
- **Git & PR hygiene:** Không bao giờ commit `.mp4`, `.png`, khóa API, OAuth token, hay đường dẫn máy cá nhân vào Git.
- **Safety:** Chỉ đọc / tư vấn / phân tích offline; không làm bot tự điều khiển game client hay vượt anti-cheat.
