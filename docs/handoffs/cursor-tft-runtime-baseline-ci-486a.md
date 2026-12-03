# Bàn giao: baseline CI Linux và Windows

- Nhánh: `cursor/tft-runtime-baseline-ci-486a`
- Nhánh được đề nghị trong phiếu: `codex/tft-runtime-baseline-ci` (không dùng, vì phiên này phải tách nhánh `cursor/…-486a`)
- Commit mã đã đo: `80a1582deb1c3de777187379915cad7c1b3b2dd5`
- Base: `013450a6d57ad766401660e6999fa92f99cceb42` (`origin/master` tại lúc tách)
- Agent: Cursor Grok
- Ngày: 2026-12-03
- Trạng thái: xong mốc 1 trên Linux; Windows chưa chạy trên máy này

## Mục tiêu

Khóa baseline kỹ thuật của kế hoạch #17, mốc 1: CI Linux và Windows, test ghi log trong thư mục tạm, đo quyết định offline, xác minh MCP replay. Không sửa runtime và không đổi dependency.

## Đã xong

- Workflow `.github/workflows/baseline.yml` trên `ubuntu-latest` và `windows-latest`, Node 22 và Python 3.12, không secret và không `TFT_SET18_ART_ZIP`.
- `scripts/test-live-run.js` là smoke standalone: log JSONL trong thư mục tạm, timeout 5 giây, xóa thư mục sau test. Không có file client thì quyết định là `hold`.
- `scripts/run-baseline.mjs` chạy Node, MCP stdio, `src/bench.js`, pytest `tft-sim` và parser HUD. File này nằm ngoài thư mục `test/` để `node --test` không tự gọi cả harness.
- Hướng dẫn ngắn: `test/harness/README.md`. Phiên bản khóa: `test/harness/versions.json`.

## Kết quả đo

Máy đo: Linux 6.12.113+, Node 22.23.5, Python 3.12.3. Commit mã `80a1582d`. Không đối chiếu nhãn tay. Không có client TFT.

| Thứ đo | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|
| Node, gồm smoke | `npm test` | 182 test | 182 pass, 0 fail, 0 skip, exit 0, 1,125 s | Có smoke standalone và MCP e2e |
| Node không gồm file e2e | `node --test` trên các file còn lại, từ harness | 181 | 181 pass, exit 0 | Harness tách e2e để chẩn đoán riêng |
| MCP stdio replay | `node --test src/mcp/e2e.test.js` | 1 test | pass, khoảng 0,56–0,69 s, không EPERM | Fixture `src/data/fixtures/replay-synthetic.json`, tổng hợp |
| Quyết định offline | `node src/bench.js` | 200000 lần `decide()` | pass; một lần đo `total_ms=14.83`, `ns_per_decision=74`, `decisions_per_sec=13483558` | State cố định trong `src/bench.js`, không mạng |
| tft-sim | `cd tft-sim && PYTHONPATH=src python3 -m pytest -q -ra` | 9 test | 8 pass, 1 skip, exit 0, 0,13 s | Skip `test_bc`: không có torch. Không tính là pass |
| HUD | `python3 scripts/test_hud_ocr.py -v` | 19 test | 14 pass, 5 skip, exit 0, 0,022 s | Skip `HudImageTests`: không có `TFT_SET18_ART_ZIP`. Không tính là pass |
| Cả harness | `node scripts/run-baseline.mjs` | các dòng trên | exit 0 | Pillow 13.0.0, numpy 1.26.4, pytest 9.2.0 |

## Đang chạy

Không có tiến trình nền của mốc này.

## Chưa xong / bị chặn

- Windows chưa được chạy trên máy này. Workflow đã có `windows-latest`; kết quả chỉ có sau khi GitHub Actions chạy.
- `src/mcp/e2e.test.js` vẫn để lại thư mục `tft-mcp-*` trong thư mục tạm. File đó ngoài phạm vi, production không đổi.
- Audit Cloud trước đây từng gặp EPERM trên pipe/socket của subprocess. Lần chạy Linux này không tái hiện. Chưa có log Windows.

## Yêu cầu dữ liệu

- Không gửi yêu cầu mới trong `docs/agents/requests/`.
- Không dùng VOD riêng, credential, hay archive HUD.

## Quyết định đã chốt

- Tách từ `013450a6`, không tách từ nhánh chưa merge.
- Node khóa dòng 22 vì mức `engines` cao nhất trong lockfile là `>=20`. Python khóa 3.12 vì `requires-python >=3.11` và HUD yêu cầu Python 3.10+.
- Thiếu fixture hoặc thiếu torch là skip có ghi nhận, không làm harness thất bại và không được gọi là pass.
- Không sửa `src/mcp/server.js` khi chưa thấy EPERM trên runner thường.

## Tham chiếu chưa merge, không nằm trong nhánh này

- `codex/compute-queue` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`. Không phải tổ tiên của base. Dành cho mốc 2 của #17.
- `codex/set19-realtime-backlog` tại `64af37199ddce6e07b6d2dba0e2464a7d234e464`. Có trên remote, không có trong clone lúc làm. Dành cho mốc 4.
- PR #14 đang mở, chưa merge. PR #16 đang draft, chưa merge. Dành cho mốc 7.

## Rủi ro và giả định

- Kết quả Windows chưa có. Một lỗi đường dẫn hoặc `python3` trên runner có thể làm job Windows hỏng dù Linux đạt.
- Số ns/quyết định phụ thuộc máy. Mốc đúng của bench là `decisions=200000` và exit 0, không phải một ngưỡng thời gian.
- Bảng `docs/agents/claims.md` trên `origin/master` chỉ còn dòng ví dụ. Không có claim trùng vùng `.github/workflows`, `scripts/test-live-run.js` hay harness.

## Cách tiếp tục

1. `git fetch origin && git log -1 --oneline origin/cursor/tft-runtime-baseline-ci-486a`
2. `npm ci && python3 -m pip install "pytest>=8" "numpy>=1.26" pillow && node scripts/run-baseline.mjs`
3. Đọc `test/harness/README.md` và `.github/workflows/baseline.yml`.
