# Bàn giao: baseline CI Linux và Windows

- Nhánh: `cursor/tft-runtime-baseline-ci-486a`
- Nhánh được đề nghị trong phiếu: `codex/tft-runtime-baseline-ci` (không dùng, vì phiên này phải tách nhánh `cursor/…-486a`)
- Commit mã đã đo: `80a1582deb1c3de777187379915cad7c1b3b2dd5`
- Base: `013450a6d57ad766401660e6999fa92f99cceb42` (`origin/master` tại lúc tách)
- Agent: Cursor Grok
- Ngày: 2026-12-03
- Trạng thái: xong mốc 1 trên runner Linux và Windows. Smoke không chứng minh client TFT.

## Mục tiêu

Khóa baseline kỹ thuật của kế hoạch #17, mốc 1: CI Linux và Windows, test ghi log trong thư mục tạm, đo quyết định offline, xác minh MCP replay. Không sửa runtime và không đổi dependency.

## Đã xong

- Workflow `.github/workflows/baseline.yml` trên `ubuntu-latest` và `windows-latest`, Node 22 và Python 3.12, không secret và không `TFT_SET18_ART_ZIP`.
- `scripts/test-live-run.js` là smoke standalone: log JSONL trong thư mục tạm, timeout 5 giây, xóa thư mục sau test. Không có file client thì quyết định là `hold`.
- `scripts/run-baseline.mjs` chạy Node, MCP stdio, `src/bench.js`, pytest `tft-sim` và parser HUD. File này nằm ngoài thư mục `test/` để `node --test` không tự gọi cả harness.
- Hướng dẫn ngắn: `test/harness/README.md`. Phiên bản khóa: `test/harness/versions.json`.

## Kết quả đo

Commit được Actions chạy: `6f44a38f7d93b1bf887e27f6ca64102cd917b9db`. Không đối chiếu nhãn tay. Không có client TFT. Hai lần chạy workflow (push và pull request) đều xanh. Số dưới đây lấy từ run [47226941345](https://github.com/defu2005/TFT/actions/runs/47226941345).

| Runner | Phiên bản | Node (không file e2e) | MCP stdio | Bench 200000 lần | pytest | HUD |
|---|---|---|---|---|---|---|
| Máy làm việc, Linux 6.12.113+ | Node 22.23.5, Python 3.12.3, numpy 1.26.4, Pillow 13.0.0, pytest 9.2.0 | 181 pass. `npm test` đủ bộ: 182 pass, 0 fail | 1 pass, không EPERM | `total_ms=14.83`, `ns_per_decision=74` | 8 pass, 1 skip, 0,13 s | 14 pass, 5 skip, 0,022 s |
| `ubuntu-latest`, Linux 7.0.0-1020-azure, job 144683614049 | Node 22.23.5, Python 3.12.16, numpy 2.5.5, Pillow 13.0.0, pytest 9.2.0 | 181 pass, 0 fail | 1 pass, `eperm: false` | `total_ms=22.05`, `ns_per_decision=110` | 8 pass, 1 skip, 0,24 s | 14 pass, 5 skip, 0,027 s |
| `windows-latest`, win32 10.0.26100, job 144683613671 | Node 22.23.5, Python 3.12.10, numpy 2.5.5, Pillow 13.0.0, pytest 9.2.0 | 181 pass, 0 fail, 939 ms | 1 pass, 631 ms, `eperm: false` | `total_ms=10.75`, `ns_per_decision=54` | 8 pass, 1 skip, 0,16 s | 14 pass, 5 skip, 0,024 s |

Harness tách file e2e ra một bước, nên bước Node ghi 181. Cộng bước MCP là 182 test Node, khớp `npm test` trên máy làm việc. Skip pytest là `test_bc` vì không có torch. Skip HUD là 5 test `HudImageTests` vì không có `TFT_SET18_ART_ZIP`. Cả hai skip không được tính là pass. Fixture MCP là `src/data/fixtures/replay-synthetic.json`.

## Đang chạy

Không có tiến trình nền của mốc này.

## Chưa xong / bị chặn

- `src/mcp/e2e.test.js` vẫn để lại thư mục `tft-mcp-*` trong thư mục tạm. File đó ngoài phạm vi, production không đổi.
- Audit Cloud trước đây từng gặp EPERM trên pipe/socket của subprocess. Runner `ubuntu-latest` và `windows-latest` của run 47226941345 không tái hiện. Production không sửa.
- Actions báo `actions/checkout@v4`, `actions/setup-node@v4` và `actions/setup-python@v5` đang bị ép chạy trên Node 24 vì Node 20 của action đã deprecated. Job vẫn xanh. Test của repo chạy trên Node 22.23.5.

## Yêu cầu dữ liệu

- Không gửi yêu cầu mới trong `docs/agents/requests/`.
- Không dùng VOD riêng, credential, hay archive HUD.

## Quyết định đã chốt

- Tách từ `013450a6`, không tách từ nhánh chưa merge.
- Node khóa dòng 22 vì mức `engines` cao nhất trong lockfile là `>=20`. Python khóa 3.12 vì `requires-python >=3.11` và HUD yêu cầu Python 3.10+.
- Thiếu fixture hoặc thiếu torch là skip có ghi nhận, không làm harness thất bại và không được gọi là pass.
- Runner thường không gặp EPERM, nên `src/mcp/server.js` giữ nguyên.

## Tham chiếu chưa merge, không nằm trong nhánh này

- `codex/compute-queue` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`. Không phải tổ tiên của base. Dành cho mốc 2 của #17.
- `codex/set19-realtime-backlog` tại `64af37199ddce6e07b6d2dba0e2464a7d234e464`. Có trên remote, không có trong clone lúc làm. Dành cho mốc 4.
- PR #14 đang mở, chưa merge. PR #16 đang draft, chưa merge. Dành cho mốc 7.

## Rủi ro và giả định

- Số ns/quyết định phụ thuộc máy. Mốc đúng của bench là `decisions=200000` và exit 0, không phải một ngưỡng thời gian. Linux runner đo 110 ns, Windows runner đo 54 ns, máy làm việc đo 74 ns.
- Job Windows xanh là smoke và test trong repo. Nó không chứng minh client TFT đang chạy.
- Bảng `docs/agents/claims.md` trên `origin/master` chỉ còn dòng ví dụ. Không có claim trùng vùng `.github/workflows`, `scripts/test-live-run.js` hay harness.

## Cách tiếp tục

1. `git fetch origin && git log -1 --oneline origin/cursor/tft-runtime-baseline-ci-486a`
2. `npm ci && python3 -m pip install "pytest>=8" "numpy>=1.26" pillow && node scripts/run-baseline.mjs`
3. Đọc `test/harness/README.md` và `.github/workflows/baseline.yml`.
