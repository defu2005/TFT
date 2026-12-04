# economy-sim

Crate Rust cho vòng lặp shop/economy synthetic của `scripts/economy-pilot/simulation.js`. Bản đối chiếu đọc từ `codex/compute-queue` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c` và được chép vào `reference/simulation.js` (chỉ đổi đường import). Commit đó chưa nằm trên `master`. Crate không gọi `scripts/economy-pilot/run.js`.

Hợp đồng và sai số: [CONTRACT.md](CONTRACT.md). Kết quả đo: [bench/](bench/). Bàn giao: [docs/handoffs/cursor-tft-rust-economy-kernel.md](../../docs/handoffs/cursor-tft-rust-economy-kernel.md). `HANDOFF.md` ở gốc thuộc bàn giao HUD và không sửa.

```sh
cargo test --manifest-path rust/economy-sim/Cargo.toml
node rust/economy-sim/tools/make-fixtures.mjs
cargo build --release --manifest-path rust/economy-sim/Cargo.toml
rust/economy-sim/target/release/economy-sim batch --output batch.json
node rust/economy-sim/tools/node-batch.mjs batch --output batch-node.json
rust/economy-sim/target/release/economy-sim check --input batch-node.json
```

`make-fixtures.mjs` cần commit đối chiếu có trong local repo vì nó so phần thân file với `git show`. `cargo test` chỉ đọc `fixtures/parity.json` đã ghi. `make-fixtures.mjs --check` so lại fixture mà không ghi đè.

CI riêng: [`.github/workflows/economy-sim.yml`](../../.github/workflows/economy-sim.yml) trên `ubuntu-latest` và `windows-latest`. Lệnh là `cargo fmt --check`, `cargo check --locked`, `cargo test --locked`, rồi `node rust/economy-sim/tools/ci-verify.mjs`. Workload ghim là CLI mặc định trong `fixtures/ci-workload.json` (seed `20261201`, 1000 scenario, 16 trial). Workflow này không thay baseline của PR #22.
