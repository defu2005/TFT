# Bàn giao: xác minh Rust economy trên Linux và Windows

- Nhánh: `cursor/tft-rust-economy-ci-533d`
- Xếp trên: PR #25, head `68e8a307548cd7cb9dfcd21e0684fad21926bb80`
- Nhánh cha: `cursor/tft-rust-economy-kernel-4b0f`
- Agent / người: cursor cloud agent
- Ngày: 2026-12-03
- Trạng thái: đang chờ run GitHub Actions của commit mã. Không merge.

## Mục tiêu

Giữ kernel và seed mặc định của #25. Thêm workflow riêng của crate, chạy `cargo fmt` / `check` / `test` và đối chiếu byte CLI Node với Rust trên workload đã ghim, trên `ubuntu-latest` và `windows-latest`. Ghi đúng run và SHA của Actions, không lấy test cục bộ làm bằng chứng cuối.

## Đã xong

- Workflow `.github/workflows/economy-sim.yml`. Path filter: `rust/economy-sim/**`, workflow này, `src/data/profile.js`, `src/engine/odds.js`. Sự kiện `push`, `pull_request`, `workflow_dispatch`.
- `rust/economy-sim/tools/ci-verify.mjs` và pin `rust/economy-sim/fixtures/ci-workload.json`.
- `make-fixtures.mjs --check` so fixture với JS, không ghi đè.
- Câu từ chối phạm vi id của CLI Node khớp CLI Rust. Kernel `sim.rs` không đổi. Seed mặc định vẫn `20261201`, 1000 scenario, 16 trial, reserve 30, 1 luồng.

## Phụ thuộc chưa merge

- PR #25 tại `68e8a307548cd7cb9dfcd21e0684fad21926bb80`. Nhánh này tách từ đó.
- `codex/compute-queue` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`. Chỉ đọc.
- Base của #25: `master` tại `013450a6d57ad766401660e6999fa92f99cceb42`.
- Không sửa baseline PR #22, không gắn runner, không đụng queue worker, không đụng VOD.

## Kết quả đo trên máy làm việc

Máy: Linux 6.12.113+, Node v22.23.5, rustc 1.83.0. Dữ liệu synthetic, chưa đối chiếu nhãn tay. Đây là kiểm tra cục bộ trước khi đẩy, chưa phải bằng chứng Actions.

| Thứ đo | Lệnh | Kết quả |
|---|---|---|
| fmt | `cargo fmt --manifest-path rust/economy-sim/Cargo.toml -- --check` | sạch, không sửa file Rust |
| test | `cargo test --locked --manifest-path rust/economy-sim/Cargo.toml` | 7 đạt |
| verifier | `node rust/economy-sim/tools/ci-verify.mjs` | 0 mismatch |
| Hash workload mặc định | seed 20261201, id `[0,1000)`, 16 trial | rows `cf9e872e7740073ae25b98e544000d3a816ebd6df538f3cd11895b787f981018`; cả file `17788d17720ee4be68fb9dde5d332ffda0815dccdff22ddc3e246e149be94f56` |
| Nguồn | so với `c80d2fd` | phần thân `e1de65412de077bf499d80252d4b04ebb704f9e5bfa8eced0fa6868c619854c0`; chỉ hai dòng import khác |

Năm biên nhỏ (seed 0, seed `4294967295`, id `9999999`, reserve 0, reserve 60) cũng trùng byte Node/Rust và trùng pin. Phạm vi số của hàng và 23 lỗi CLI chung đều khớp trên máy này.

## Actions

Chưa có run. `workflow_dispatch` được khai báo nhưng GitHub chỉ cho bấm khi file workflow đã ở nhánh mặc định. Tín hiệu dùng để bàn giao là `push`. Số run và SHA sẽ được ghi vào bản bàn giao sau, đúng commit mà Actions chạy.

## Đang chạy

Không có tiến trình nền.

## Chưa xong / bị chặn

- Chưa có run Ubuntu/Windows trên GitHub.
- `workflow_dispatch` chưa gọi được trước khi workflow vào `master`.
- Không đo workload 80k trên CI. Workload CI là mặc định đã đo ở #25.
- Chưa gắn runtime và chưa có worker hàng đợi.

## Quyết định đã chốt

- Không đổi kernel và không hạ mặc định.
- Hash cả file JSON, không chỉ `rowsSha256`, để lộ lệch byte giữa hai OS.
- Checkout CI tắt `core.autocrlf` rồi `git reset --hard` để fixture trong working tree giữ LF.

## Cách tiếp tục

1. `git status` và đọc workflow `.github/workflows/economy-sim.yml`.
2. `node rust/economy-sim/tools/ci-verify.mjs` khi commit `c80d2fd` có trong local.
3. Đọc run Actions theo SHA được ghi ở mục Actions sau khi có.
