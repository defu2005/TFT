# Bàn giao adapter Rust economy shard

- Issue #41. Nhánh `codex/rust-economy-shard`, trạng thái xong mốc thử nghiệm, chờ PO review.
- Base PR #36 `cursor/tft-rust-economy-ci-533d` tại `4b02d4296f32678fb5fa9d0a56b8665377bd39d7`.
- Oracle Node và queue PR #33 tại `68631b5c1ad58e13abd9997e9094714ec6394b4f`.
- Commit adapter `bad0b2a45cc70d461818691320d84f7b38d5f918`. Codex, 2026-12-04.

## Hợp đồng thử nghiệm

`economy-shard` nhận manifest synthetic và khoảng shard nửa mở. Summary giữ shape của `groups` v1 đã đối chiếu, gồm tổng chỉ số của từng arm và cặp gain/loss theo từng phân đoạn. Manifest và summary của Rust có schema riêng. Fingerprint băm JSON compact của `run`, gồm thông số đã chuẩn hóa, định danh runner Rust và SHA-256 mã Rust/Cargo được nhúng lúc build. Fixture chính cho fingerprint `290c72b6c2f017e695a3d2d4b44b9f4d32a9053c220a990953a9aff3d3b9c00c` trên checkout đã thử.

Adapter công bố bằng hard link cùng thư mục, báo lỗi nếu đích tồn tại, và dọn file tạm khi ghi hoặc công bố thất bại trong luồng xử lý bình thường. Kernel, CLI batch cũ và lockfile giữ nguyên. `default-run` giữ entry point mặc định `economy-sim` sau khi Cargo thêm binary mới.

## Kiểm thử

Linux x86_64, Rust 1.83.0, Node 24.22.3, Python 3.12.14. Dữ liệu chỉ gồm fixture synthetic, không có nhãn tay.

| Seed | Reserve / scenarioReserve | Shard size | Khoảng shard | Số scenario theo khoảng | Trial mỗi scenario mỗi arm |
|---:|---:|---:|---|---|---:|
| 20261203 | 20 / 43 | 13 | [0, 12), [3, 4), [11, 12) | 149, 13, 6 | 8 |
| 4294967295 | 0 / 0 | 4 | [1, 3) | 6 | 2 |
| 0 | 60 / 60 | 7 | [2, 3) | 3 | 3 |

- `cargo fmt --check`, `cargo check --locked`, `cargo test --locked` với manifest của crate đều đạt. Rust có 7 test đạt.
- `node rust/economy-sim/tools/shard-verify.mjs ../queue-oracle rust/economy-sim/target/debug/economy-shard` đạt. Cả 5 khoảng khớp toàn bộ giá trị `groups` với `run.js summarize` của #33. Mỗi khoảng cho output Rust lặp lại giống byte. Verifier kiểm manifest/range sai, fingerprint từ nguồn Rust, bảo toàn đích có sẵn, cleanup sau công bố lỗi và cuộc đua hai tiến trình ghi cùng đích.
- Validator nguyên bản của #33 nhận summary Node gốc và từ chối summary Rust. Lệnh `python3 scripts/compute-queue/test_smoke.py` của oracle chạy claim/submit/combine cho 1 job Node với 4 scenario, trên remote Git tạm. `node --test scripts/economy-pilot/simulation.test.js` ở cùng SHA có 4 test đạt.
- `node rust/economy-sim/tools/ci-verify.mjs` của #36 giữ nguyên kết quả trên Linux. 6 workload khớp byte, 22 ca CLI chung, `mismatches: []`.

## Giới hạn

Rust summary chưa sẵn sàng để submit hoặc combine với queue #33. Queue v1 ràng buộc schema và fingerprint của manifest Node. Cần review một hợp đồng queue/receipt nhận biết provenance Rust trước khi chạy worker qua queue. Chưa chạy adapter này trên Windows hoặc batch lớn. Lệnh tái tạo và schema xem trong [README của crate](../../rust/economy-sim/README.md).
