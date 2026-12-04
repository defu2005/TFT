# Bàn giao audit receipt Rust

- Issue #41, nhánh `codex/rust-economy-queue-audit`, chờ review.
- Base #55 `e965c044f30fc581ec9ab94bf18ace305b7379be`; commit mã `0bb1f8f04c5f407b7e23fdaa7ca73953b40c1b0b`.
- Queue nền #33 `68631b5c1ad58e13abd9997e9094714ec6394b4f`; audit #39 `82d6b027bdafb0b65fb33f696069dcfa6604a84c`.
- Snapshot batch Node lịch sử `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`.

## Lát tích hợp

CLI Rust tiếp tục nhận đúng blob queue #33 cho lease và combine. Lệnh `audit` cần blob `queue.py` của #39. Rust kế thừa logic kiểm partition, đọc receipt và checksum của #39 rồi kiểm binding schema, fingerprint, provenance, range và toàn bộ số đếm theo hợp đồng #55. Manifest, version summary và fingerprint Rust giữ nguyên. Queue và audit Node vẫn chạy qua CLI upstream.

Audit Rust báo job chưa submit, khoảng thiếu, khoảng chồng lấn và receipt thiếu hoặc lỗi. Thư mục kết quả của một job đã submit có nhiều file receipt sẽ báo `duplicate`. `samples_checked` chỉ cộng receipt hợp lệ mà job trỏ tới. Audit đọc Git HEAD của remote và trả báo cáo JSON; dùng trường `ok` để xử lý báo cáo có lỗi, như trên #39.

## Lệnh tái lập

Chạy từ nhánh thử. Test tự tạo bare Git remote tạm, sau đó dọn thư mục. Tất cả lease và thay đổi synthetic fixture nằm trên các remote tạm này.

```sh
git fetch origin refs/pull/33/head refs/pull/39/head refs/heads/codex/compute-queue
git worktree add --detach ../queue-oracle 68631b5c1ad58e13abd9997e9094714ec6394b4f
git worktree add --detach ../queue-audit-oracle 82d6b027bdafb0b65fb33f696069dcfa6604a84c

crate=rust/economy-sim
cargo fmt --check --manifest-path "$crate/Cargo.toml"
cargo build --locked --manifest-path "$crate/Cargo.toml"
cargo test --locked --manifest-path "$crate/Cargo.toml"
bin="$crate/target/debug/economy-shard"
python3 scripts/compute-queue/test_rust_queue.py ../queue-oracle "$bin" --audit-oracle ../queue-audit-oracle -v
node "$crate/tools/shard-verify.mjs" ../queue-oracle "$bin"
(cd ../queue-audit-oracle && python3 scripts/compute-queue/test_audit.py -v && python3 scripts/compute-queue/test_smoke.py)
(cd ../queue-oracle && python3 scripts/compute-queue/test_smoke.py && node --test scripts/economy-pilot/simulation.test.js)
```

Với batch Rust trên remote tạm đã cấu hình, lệnh đọc báo cáo là:

```sh
python3 scripts/compute-queue/rust_queue.py \
  --queue-script ../queue-audit-oracle/scripts/compute-queue/queue.py \
  --remote queue rust-queue-synthetic audit
```

## Kết quả và giới hạn

- 8 test tích hợp pass. Hai receipt Rust do #33 và #39 ghi được audit chung. Hai đường combine có cùng kết quả cho 17 scenario, 85 trial mỗi arm. Audit phát hiện file receipt trùng, job hoặc receipt thiếu, thiếu/chồng dải và lỗi checksum, fingerprint, provenance, version, range hoặc số đếm. Các ca binding sai dùng checksum đã tính lại.
- 5 batch Node lịch sử có audit `ok` và combine giống nhau trên #33/#39. Báo cáo, fingerprint và Git tree của các batch giống nhau trước và sau lượt ghi Rust trên cùng remote tạm.
- 7 test Rust, 6 test audit upstream và 4 test Node simulation pass. Hai smoke upstream đạt; verifier Rust/Node khớp 5 khoảng. 0 fail, 0 skip.
- Môi trường Linux, Rust 1.83.0, Python 3.12.14, Node 24.22.3. Phạm vi thử là Rust lease và audit #39; GitHub file-slot ngoài lát này.
