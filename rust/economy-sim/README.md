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

## Adapter shard synthetic (#41)

`economy-shard` chạy một khoảng shard [from, to) bằng kernel Rust hiện có. Ví dụ sau ghi shard cuối của fixture vào thư mục tạm mới.

```sh
scratch=$(mktemp -d)
cargo run --locked --manifest-path rust/economy-sim/Cargo.toml --bin economy-shard -- \
  rust/economy-sim/fixtures/synthetic-shard-manifest.json 11 12 "$scratch/summary.json"
```

- Manifest `tft.economy-rust-shard-manifest.v1` nhận `scenarios` (1–10.000.000), `trials` (1–100.000), `shardSize` (1–10.000), `seed` (0–2³²−1) và profile `synthetic-default-profile` với `0 <= reserve <= scenarioReserve <= 60`. Chỉ số shard bắt đầu từ 0. Shard cuối dừng ở `scenarios` kể cả khi chưa đủ `shardSize` dòng.
- Summary `tft.economy-rust-shard-summary.v1` giữ `from`, `to` và số đếm nguyên của `groups` theo Node #33. Các nhóm gồm `all` và phân đoạn theo pool, tier, level, need. Mỗi nhóm giữ `scenarios`, tổng chỉ số của ba arm và số cặp gain/loss. Thứ tự key của nhóm không có ý nghĩa.
- `run` chứa manifest đã chuẩn hóa, định danh runner Rust và SHA-256 từng file Rust/Cargo dùng để tạo chương trình. `fingerprint` là SHA-256 của UTF-8 JSON compact riêng của `run`, giữ thứ tự key như khi xuất, bỏ LF cuối file. Fingerprint dùng chung giữa các khoảng của cùng cấu hình và mã nguồn. Hash này nhận dạng cấu hình và nguồn tại lúc build.
- Thư mục đích phải tồn tại và hỗ trợ hard link. Adapter ghi và flush file tạm cùng thư mục rồi mới công bố bằng hard link. Đích đã tồn tại làm lệnh trả lỗi, kể cả khi nội dung trùng. Với hai lần chạy đồng thời vào cùng một đích, một lần thành công. Khi công bố lỗi, adapter dọn file tạm trong luồng xử lý lỗi bình thường.
- Queue #33 yêu cầu schema và fingerprint Node v1, nên từ chối summary này. Adapter dành cho đối chiếu offline. Việc tích hợp hàng đợi và hợp đồng receipt cho Rust còn chờ review.

Để đối chiếu với runner gốc, tạo worktree tại head #33 và truyền đường dẫn của worktree đó vào verifier.

```sh
git fetch origin refs/pull/33/head
git worktree add --detach ../queue-oracle 68631b5c1ad58e13abd9997e9094714ec6394b4f
cargo build --locked --manifest-path rust/economy-sim/Cargo.toml
node rust/economy-sim/tools/shard-verify.mjs ../queue-oracle rust/economy-sim/target/debug/economy-shard
```

Nhánh thử tích hợp queue có CLI riêng dùng nền #33. Dùng
`economy-shard --describe-run MANIFEST.json` để tạo manifest của batch Rust từ
chính binary sẽ chạy shard. Xem [hợp đồng và lệnh kiểm thử tích hợp](../../docs/handoffs/codex-rust-economy-queue.md).
