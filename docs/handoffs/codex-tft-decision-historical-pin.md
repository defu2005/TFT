# Bàn giao oracle quyết định lịch sử

- Nhánh `codex/tft-decision-historical-pin`
- Trạng thái xong mốc #48, 2026-12-04 UTC
- Base #43 `efa02c3ca73ecc6281b9372b8d39deb38894e93f`
- Commit mã `7f01b288e465bc9f451d737bafa8126b1037646b`
- SHA nguồn oracle `013450a6d57ad766401660e6999fa92f99cceb42`
- Blob expected `0076f64c04c1c7ae2b13ad578de31a84498c63d3`, giống #43

`pin` dựng cây lịch sử trong thư mục tạm và kiểm lại 11 ca bằng hai entry point MCP và CLI. Mọi dependency nội bộ, fixture replay và lockfile đến từ cùng một Git tree. Harness, manifest và expected đến từ nhánh gọi lệnh. Dependency npm dùng cache offline. `generate` dùng cùng SHA nguồn. `npm test` tiếp tục chạy kiểm tra hẹp với source hiện tại. Chuẩn hóa JSONL vẫn bỏ `ts` và `latencyMs`; stderr bỏ timestamp và token `ms=`.

## Kết quả đã chạy

Linux, Node v24.22.3. Cache nạp bằng `npm ci --ignore-scripts`. Dữ liệu là 11 ca synthetic.

| Checkout | Lệnh | Kết quả |
|---|---|---|
| `7f01b288e465bc9f451d737bafa8126b1037646b` | `npm test` | 190 đạt, 0 lỗi, 0 bỏ qua |
| Stack tạm `ee40eab0a4e47a6c96b5ec38d8b36bcf90429d81` | `npm test` | 217 đạt, 0 lỗi, 0 bỏ qua |
| Cả hai checkout | `node test/harness/decision-parity/run.mjs pin` | SHA lịch sử đúng, MCP và CLI 11/11, exit 0 |
| Stack tạm | `node test/harness/decision-parity/run.mjs generate` rồi `git diff --exit-code -- test/harness/decision-parity/expected/oracle.json` | 11 ca, diff rỗng, exit 0 |

Stack tạm dựng bằng cherry-pick các commit #43 rồi áp dụng bản sửa lên #32 `4c987bdc100e23b2291bcdc305b5e1cf9a4cb9a3`. `git diff --exit-code 4c987bdc -- src package.json package-lock.json` trả 0.

| Thay đổi tạm trong checkout kiểm thử | Lệnh `run.mjs` | Kết quả |
|---|---|---|
| `frames[1].gold = 1` trong `src/data/fixtures/replay-synthetic.json` | `check` / `pin` | `check` exit 1 tại `replay-synthetic#1`; `pin` vẫn đạt 11/11 từ fixture lịch sử |
| `sufficient.input.gold = 1` trong danh sách `minimal` của `cases/manifest.json` | `pin` | exit 1, lệch MCP và CLI tại `sufficient` |
| `cases.sufficient.mcp.action = "hold"` trong expected | `pin` | exit 1, lệch MCP tại `sufficient` |
| Đổi đường dẫn nguồn trong manifest thành `src/data/fixtures/missing.json` | `pin` | exit 1, nêu đường dẫn fixture và SHA nguồn |
| Repo Git tạm thiếu object commit lịch sử | `pin` / `generate` | Cả hai exit 1, nêu SHA cần lấy, không tạo expected |

Chạy lại từ gốc repo theo [README của harness](../../test/harness/decision-parity/README.md). Lệnh lịch sử cần Git, tar, đủ Git objects tại máy và cache npm đã được chuẩn bị theo lockfile lịch sử.
