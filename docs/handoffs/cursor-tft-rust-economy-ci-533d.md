# Bàn giao: xác minh Rust economy trên Linux và Windows

- Nhánh: `cursor/tft-rust-economy-ci-533d`
- Xếp trên: PR #25, head `68e8a307548cd7cb9dfcd21e0684fad21926bb80`
- Nhánh cha: `cursor/tft-rust-economy-kernel-4b0f`
- Commit đã chạy trên Actions: `dfdd310db23a15823f2ecb44a6a7e23265223574`
- File bàn giao này không đổi mã đã chạy. Kernel và seed mặc định giữ nguyên.
- Agent / người: cursor cloud agent
- Ngày: 2026-12-04
- Trạng thái: xong mốc kiểm CI. Không merge.

## Mục tiêu

Giữ kernel và seed mặc định của #25. Thêm workflow riêng của crate, chạy `cargo fmt` / `check` / `test` và đối chiếu byte CLI Node với Rust trên workload đã ghim, trên `ubuntu-latest` và `windows-latest`. Bằng chứng là run Actions, không phải test cục bộ.

## Đã xong

- Workflow `.github/workflows/economy-sim.yml`. Path filter: `rust/economy-sim/**`, workflow này, `src/data/profile.js`, `src/engine/odds.js`. Sự kiện `push`, `pull_request`, `workflow_dispatch`.
- `rust/economy-sim/tools/ci-verify.mjs` và pin `rust/economy-sim/fixtures/ci-workload.json`.
- `make-fixtures.mjs --check` so fixture với JS, không ghi đè.
- Câu từ chối phạm vi id của CLI Node khớp CLI Rust. `sim.rs` không đổi. Seed mặc định vẫn `20261201`, 1000 scenario, 16 trial, reserve 30, 1 luồng.

## Phụ thuộc chưa merge

- PR #25 tại `68e8a307548cd7cb9dfcd21e0684fad21926bb80`. Nhánh này tách từ đó.
- `codex/compute-queue` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`. Chỉ đọc.
- Base của #25: `master` tại `013450a6d57ad766401660e6999fa92f99cceb42`.
- Không sửa baseline PR #22, không gắn runner, không đụng queue worker, không đụng VOD.

## Actions

Run [47233129677](https://github.com/defu2005/TFT/actions/runs/47233129677), sự kiện `push`, SHA `dfdd310db23a15823f2ecb44a6a7e23265223574`. rustc 1.83.0 (`90b35a623`, 2024-11-26). Node v22.23.5. Dữ liệu synthetic, chưa đối chiếu nhãn tay. Không có mismatch.

| Job | Runner | Kết luận | Kết thúc |
|---|---|---|---|
| [144705150060](https://github.com/defu2005/TFT/actions/runs/47233129677/job/144705150060) | `ubuntu-latest`, Linux 7.0.0-1020-azure | success | 2026-12-04T00:05:33Z |
| [144705150544](https://github.com/defu2005/TFT/actions/runs/47233129677/job/144705150544) | `windows-latest`, 10.0.26100 | success | 2026-12-04T00:05:39Z |

Cả hai job: `cargo fmt --check` sạch, `cargo check --locked` sạch, `cargo test --locked` 7 đạt, `node rust/economy-sim/tools/ci-verify.mjs` in `mismatches: []`.

Workload ghim `default-cli` (seed `20261201`, id `[0, 1000)`, 16 trial, 1 luồng, 48000 lượt). Cùng hash trên Linux và Windows, Node và Rust:

| Hash | Giá trị |
|---|---|
| `rowsSha256` | `cf9e872e7740073ae25b98e544000d3a816ebd6df538f3cd11895b787f981018` |
| Cả file JSON | `17788d17720ee4be68fb9dde5d332ffda0815dccdff22ddc3e246e149be94f56` |

Năm biên (`seed-zero`, `seed-max`, `id-max`, `reserve-zero`, `reserve-max`) cũng trùng byte và trùng pin trên cả hai OS. Working tree của fixture không có CR (`crlf: false`). `profile.js` blob `1e1e0acdce1f96f6f2a772ebbaaa508c1aaee8df` và `odds.js` blob `b0694a4879655182bf4564727e635a9bbec0224c` trùng `c80d2fd`. Phần thân `simulation.js` là `e1de65412de077bf499d80252d4b04ebb704f9e5bfa8eced0fa6868c619854c0`. 22 lỗi CLI chung có cùng exit và cùng câu chữ trên Node và Rust. `economy-sim check` nhận JSON của Node.

## Đang chạy

Không có tiến trình nền.

## Chưa xong / bị chặn

- `workflow_dispatch` có trong file nhưng GitHub chỉ cho bấm khi workflow đã ở nhánh mặc định. Tín hiệu đã chạy là `push` ở run trên.
- Không đo workload 80k trên CI. Workload CI là mặc định đã đo ở #25.
- Chưa gắn runtime và chưa có worker hàng đợi.
- Actions cảnh báo `actions/checkout@v4` và `actions/setup-node@v4` bị ép chạy trên Node 24. Job vẫn xanh. Test của repo chạy trên Node 22.23.5.

## Quyết định đã chốt

- Không đổi kernel và không hạ mặc định.
- Hash cả file JSON, không chỉ `rowsSha256`, để lộ lệch byte giữa hai OS. Hai OS ra cùng hash.
- Checkout CI tắt `core.autocrlf` rồi `git reset --hard` để fixture trong working tree giữ LF.

## Cách tiếp tục

1. Đọc run [47233129677](https://github.com/defu2005/TFT/actions/runs/47233129677) trên SHA `dfdd310db23a15823f2ecb44a6a7e23265223574`.
2. `node rust/economy-sim/tools/ci-verify.mjs` khi commit `c80d2fd` có trong local.
3. Không sửa workflow baseline của PR #22.
