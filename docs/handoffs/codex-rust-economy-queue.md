# Bàn giao thử tích hợp Rust với compute queue

- Issue #41, nhánh `codex/rust-economy-queue`, chờ PO review.
- Base PR #53 tại `6f83b7881ff5138a7de37232a28a3ed9afe0c96f`. Commit mã thử `9e005568f193094971494de0b5002df84d557a4b`.
- Nền queue và oracle Node PR #33 tại `68631b5c1ad58e13abd9997e9094714ec6394b4f`. Đối chiếu audit PR #39 tại `82d6b027bdafb0b65fb33f696069dcfa6604a84c`.
- Snapshot receipt Node lịch sử tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`.

## Hợp đồng thử

CLI `rust_queue.py` yêu cầu đường dẫn đến đúng blob `queue.py` của #33. Nó dùng lại cơ chế lease, push, receipt, combine và toàn bộ kiểm tra số đếm của #33. CLI Node `queue.py` giữ nguyên và tiếp tục dùng manifest/summary v1.

`economy-shard --describe-run INPUT.json` xuất manifest batch Rust. Nội dung chính là đối tượng `run` của summary `tft.economy-rust-shard-summary.v1`, với schema manifest trong `run.manifest.schema`. Queue yêu cầu đúng các byte JSON compact do Rust xuất, kết thúc bằng một LF. Fingerprint là SHA-256 khi bỏ LF đó. Manifest ghim cấu hình, định danh runner và SHA-256 các file Rust/Cargo tại lúc build. Dùng cùng bản build để tạo manifest và chạy các shard.

Rust submit và combine kiểm schema, fingerprint, toàn bộ `run` và shard range. Sau các kiểm tra đó, validator #33 kiểm shape, bounds và các đẳng thức cộng của metrics. Receipt băm và lưu nguyên summary Rust. Fingerprint nhận dạng cấu hình và nguồn build. Mô hình tin cậy vẫn dựa trên manifest và quyền ghi ref; lease và checksum vận hành theo #33.

Resume dùng lại worker và attempt còn hạn. `inspect` đọc lease, `renew` gia hạn cùng attempt và `submit` dùng lại summary đã ghi. Hai client claim đồng thời chỉ có một commit thành công; claim lại khi lease còn hạn hoặc sau khi submit bị từ chối. Submit lặp hay sai attempt giữ nguyên HEAD của remote.

## Tái lập

Các lệnh chạy từ gốc nhánh thử. Suite Python tự tạo và dọn bare remote, hai client trở lên, batch Rust và bản sao chỉ đọc của các batch lịch sử.

```sh
git fetch origin refs/pull/33/head refs/heads/codex/compute-queue
git worktree add --detach ../queue-oracle 68631b5c1ad58e13abd9997e9094714ec6394b4f
crate=rust/economy-sim
cargo fmt --check --manifest-path "$crate/Cargo.toml"
cargo check --locked --manifest-path "$crate/Cargo.toml"
cargo test --locked --manifest-path "$crate/Cargo.toml"
cargo build --locked --manifest-path "$crate/Cargo.toml"
bin="$crate/target/debug/economy-shard"
python3 scripts/compute-queue/test_rust_queue.py ../queue-oracle "$bin" -v
node "$crate/tools/shard-verify.mjs" ../queue-oracle "$bin"
node "$crate/tools/ci-verify.mjs"
(cd ../queue-oracle && python3 scripts/compute-queue/test_smoke.py)
(cd ../queue-oracle && node --test scripts/economy-pilot/simulation.test.js)
git fetch origin refs/pull/39/head
git worktree add --detach ../queue-audit-oracle 82d6b027bdafb0b65fb33f696069dcfa6604a84c
(cd ../queue-audit-oracle && python3 scripts/compute-queue/test_audit.py -v)
```

## Kết quả

Linux, Rust 1.83.0, Node 24.22.3, Python 3.12.14. Các suite trên có 0 fail và 0 skip.

- Tích hợp Python: 4 test đạt. Seed 20261204, reserve 20, scenarioReserve 43, shard size 7. Cặp job [0, 1) và [1, 3) gộp được 17 scenario, 85 trial mỗi arm, toàn bộ `groups` khớp Node. Test bao phủ claim đồng thời, resume, submit lặp, range trùng hoặc sai, fingerprint/provenance/schema sai, số đếm sai và receipt bị sửa cùng checksum.
- Năm batch Node lịch sử combine theo hợp đồng cũ trước và sau lượt ghi Rust trên cùng remote tạm. Kết quả JSON và fingerprint giống nhau. Git diff của lượt ghi chỉ chứa job và receipt Rust. Batch scale được đọc từ receipt lịch sử.
- Cargo fmt/check/build đạt, 7 test Rust đạt. Verifier shard #53 khớp 5 khoảng trên 3 cấu hình. Verifier #36 khớp byte 6 workload, 22 ca CLI chung và `mismatches: []`.
- Smoke queue #33 đạt với 1 job Node trên remote tạm. Node simulation 4 test đạt. Audit #39 đạt 6 test trên stack riêng.

## Giới hạn

Thử nghiệm chỉ dùng lease và blob queue #33. Hỗ trợ Rust trong CLI audit #39 và luồng GitHub file-slot còn ngoài phạm vi. Suite vòng đời chạy trên Linux với batch synthetic nhỏ. Việc tích hợp chính thức chờ PO chốt cách ghép với các stack queue.
