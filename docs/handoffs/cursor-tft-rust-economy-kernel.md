# Bàn giao: kernel economy Rust theo seed

- Nhánh: `cursor/tft-rust-economy-kernel-4b0f`
- Nhánh issue đề nghị: `codex/tft-rust-economy-kernel`. Phiên Cursor cloud này phải dùng tiền tố `cursor/` và hậu tố `-4b0f`.
- Commit kernel đã đo: `626a046e440603521b210e8c84b26e08df03eec1`
- File bàn giao này không đổi mã đã đo. `HANDOFF.md` ở gốc là bàn giao HUD, không sửa.
- Agent / người: cursor cloud agent
- Ngày: 2026-12-03
- Trạng thái: xong mốc #21, chờ người điều phối. Không merge.

## Mục tiêu

Port `rngFor`, `makeScenario`, `simulateArm`, `runScenario` sang crate `rust/economy-sim/`, giữ ngữ nghĩa 32-bit của JS, thứ tự rút và 3 arm. Khóa parity trên fixture JS trước khi đo. Đo CLI release và CLI Node cùng máy, cùng n, cùng 1 luồng.

## Đã xong

- Crate mới, CLI `batch` và `check`. Mặc định giữ seed `20261201`, 1000 scenario, 16 trial, reserve 30, 1 luồng.
- Bản JS đối chiếu trong `rust/economy-sim/reference/simulation.js`. Phần thân trùng `c80d2fd`; chỉ hai đường import đổi.
- Fixture `rust/economy-sim/fixtures/parity.json` sinh từ JS: nhiều seed (kể cả `4294967295`), shop mở, pool cạn, pool tranh chấp, reserve, và lỗi lên cấp khi phá reserve.
- `cargo test` 7 test đạt, trong đó parity nguyên và hash batch.
- Benchmark đã chạy. Số nằm ở `rust/economy-sim/bench/`.

## Phụ thuộc chưa merge

Đọc, không sửa, không nhập nhánh:

- `codex/compute-queue` @ `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`
- File gốc: `scripts/economy-pilot/simulation.js`
- Base của nhánh này: `master` @ `013450a6d57ad766401660e6999fa92f99cceb42`
- `profile.js` và `odds.js` của hai commit là cùng blob

## Kết quả đo

Máy: Linux 6.12.113+ x86_64, Intel Xeon, 4 CPU, Node v22.23.5, rustc 1.83.0. Dữ liệu synthetic, không đối chiếu nhãn tay. Một luồng mỗi bên. Ba lượt sau một warmup, không bỏ lượt. `lượt` = một lần `simulateArm` = `scenarios × trials × 3`.

Parity trước khi tính giờ: `economy-sim check` trên JSON của Node, cùng hash hàng.

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| cargo test | `626a046e` | `cargo test --manifest-path rust/economy-sim/Cargo.toml` | 6 unit + 1 parity | 7 đạt | Fixture JS, sai số nguyên = 0 |
| Hash CLI mặc định | release của commit kernel | `bench/default-cli.json` | 1000 id × 16 trial × 3 arm = 48000 | `cf9e872e7740073ae25b98e544000d3a816ebd6df538f3cd11895b787f981018` | Rust và Node trùng |
| Wall CLI mặc định | seed 20261201, id `[0,1000)`, 16 trial, 1 luồng | `batch --threads 1` | 3 lượt sau warmup | Rust mean 0.01957 s (0.01864–0.02062). Node mean 0.09236 s (0.09011–0.09362) | Ngắn, startup chiếm phần lớn |
| Lượt/giây theo wall, CLI mặc định | cùng trên | cùng trên | 48000 / wall | Rust mean 2.457e6. Node mean 5.199e5 | Không dùng để đổi mặc định |
| VmHWM CLI mặc định | Linux `/proc/self/status` | cùng trên | 3 lượt | Rust 3320–3412 KiB. Node 62560–63424 KiB | Sau khi ghi JSON |
| Hash CLI 80k | seed 20261202, id `[0,80000)`, 32 trial | `bench/measure-80k.json` | 7_680_000 lượt | `8ddb738db5fcda82ac38cd5ae21f85e83a5b06c470550a1d48a7ded569873228` | `check` báo parity ok |
| Wall CLI 80k | cùng trên | cùng trên | 3 lượt sau warmup | Rust mean 2.454 s (2.451–2.460). Node mean 6.905 s (6.685–7.169) | Kernel Rust mean 2.225 s, Node 6.373 s |
| Lượt/giây theo wall, CLI 80k | cùng trên | cùng trên | 7_680_000 / wall | Rust mean 3.129e6. Node mean 1.113e6 | Kernel: Rust 3.452e6, Node 1.206e6 |
| VmHWM CLI 80k | Linux | cùng trên | 3 lượt | Rust 59152–59252 KiB. Node 271936–272756 KiB | |

Sai số float khóa trước các lượt này: trường nguyên và `k/2^32` đúng bằng; trần JSON thập phân của lần rút là `2^-52`. Lỗi JSON quan sát trên fixture là `1.1102230246251565e-16`. Hợp đồng batch không có trường float.

## Đang chạy

Không có tiến trình nền.

## Chưa xong / bị chặn

- Chưa gắn vào `scripts/economy-pilot/run.js`. Đúng phạm vi PR.
- Chưa đo Windows. VmHWM chỉ có trên Linux.
- `--threads` khác 1 bị từ chối. Chưa có pool luồng.
- `freeRolls` không có trong vòng lặp nguồn, nên không port.
- Bảng `docs/agents/claims.md` trên `origin/master` chỉ còn dòng ví dụ. Issue #21 giao `rust/economy-sim/`. Agent không sửa bảng claim.
- Không chạy lại job shard 100000 × 32 của runner Node. Workload 80k là CLI kernel, không phải ghi shard.

## Yêu cầu dữ liệu

- Không gửi request mới.
- Không có response đang chờ cho crate này.
- Không giao dataset ngoài fixture synthetic trong crate.

## Quyết định đã chốt

- Giữ 3 arm, RNG riêng từng arm trong một trial, và thứ tự rút tier rồi bản trong từng ô.
- Không đổi mặc định sau khi thấy bản Rust hết wall nhanh hơn trên máy này.
- Không nhập code từ `codex/compute-queue` ngoài snapshot vòng lặp.

## Rủi ro và giả định

- Odds là bảng mặc định của repo, synthetic, chưa kiểm với game.
- So sánh giờ là hai CLI batch ghi cùng JSON, không phải `run.js` với worker và đĩa shard.
- Máy 4 CPU nhưng cả hai bên chạy 1 luồng.

## Cách tiếp tục

1. `git status` và đọc `rust/economy-sim/CONTRACT.md`.
2. `cargo test --manifest-path rust/economy-sim/Cargo.toml`
3. Đọc `reference/simulation.js` trước khi sửa công thức.
