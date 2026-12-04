# Bàn giao Rust decision-core buy và hold

- Issue [#44](https://github.com/defu2005/TFT/issues/44), thuộc mốc #17
- Nhánh `codex/rust-decision-buy-hold`
- Commit mã `7300518944cecef170543f16524c51c71d5740d4` đứng ngay trước commit bàn giao
- Agent Codex, ngày 2026-12-04, trạng thái xong mốc và chờ PO review

## Base và nhánh xếp chồng

Commit cha của phần triển khai là `58503312199ae65641e73c5a5d1a507bfa67aa83`. Oracle Node lấy hành vi từ `013450a6d57ad766401660e6999fa92f99cceb42`. GitHub dùng nhánh base `cursor/decision-parity-offline-781d` của [#43](https://github.com/defu2005/TFT/pull/43). Tại lúc kiểm tra, đầu nhánh là `efa02c3ca73ecc6281b9372b8d39deb38894e93f`, thêm một commit tách kiểm tra pin khỏi kiểm tra đầu ra. Commit đó giữ nguyên manifest, expected và mã Node được đối chiếu.

Không cần xếp lại để PO review. Merge base của diff vẫn là SHA đã ghim. Đã áp riêng commit mã lên `efa02c3` trong worktree tạm, không xung đột. Trên worktree đó, lệnh `pin`, 8 test harness và toàn bộ so sánh Node/Rust đều qua. Sau khi PO quyết định cách tích hợp #43, xác định lại base theo lịch sử trên master trước khi chuyển draft sang luồng tích hợp.

## Phạm vi

- Crate độc lập nhận một JSON state trên stdin và trả một JSON report trên stdout. State theo schema MCP mặc định. Vàng và cấp null hoặc có cờ unknown đi vào factors dưới dạng null. Ô shop trống và ô chưa đọc có trace riêng. Nếu cấp chưa biết, `hit` của ứng viên đã chấm là null.
- Mua dùng giá hiển thị nếu có, kể cả 0. Giá bỏ trống dùng tier và giá null chặn mua. Tier vẫn dùng để tính odds. Điểm tính trên số bản sở hữu, pool, độ khẩn và lãi bị mất. Giữ ô sớm hơn khi điểm thô hòa. Trace giữ thứ tự ô.
- Dùng điểm cạnh tranh XP/roll/sell để xác định khi nào buy/hold đúng với Node, gồm nhánh mua trước khi roll nếu ngân sách còn đủ. Khi Node chọn hành động ngoài lát, trả `decision.action = "unsupported"` với lý do `xp`, `roll` hoặc `sell`. Các cấu hình rules, profile, item và dấu hiệu extension Set 19 được nhận diện ở đầu vào cũng trả `unsupported`. Metadata lạ thông thường bị bỏ qua.
- Đối chiếu quyết định trong phạm vi, ô chọn, điểm, hit, factors và toàn bộ trace buy theo thứ tự. Oracle MCP cho biết ô chọn qua chuỗi lý do, còn điểm và hit lấy từ ứng viên tương ứng. Hold có quyết định riêng và trace buy. Phép so sánh dùng canonicalization của #43. Rust chỉ xuất trace buy, không xuất trace XP/roll/sell, lý do tự nhiên, caveats hay log CLI production.
- Ca stale chỉ xét state sau khi HUD đã bị loại. Việc kiểm tra thời gian stale và giao diện realtime Set 19 nằm ngoài lát này. Số liệu chỉ dựa trên fixture synthetic, không đo parity toàn engine hoặc ván thật.

## Kiểm thử

Chạy trên Linux với Node v24.22.3 và Cargo/Rust 1.100.1. Lockfile của Cargo được dùng qua `--locked`.

| Lệnh | Kết quả |
| --- | --- |
| `node rust/decision-core/tools/compare.mjs` | 11 ca MCP đã khóa và 14 ca MCP bổ sung đều khớp phép chiếu, không bỏ ca. Trong 11 ca đã khóa có 10 quyết định buy/hold và 1 XP trả unsupported. |
| `node test/harness/decision-parity/run.mjs check` | 11 ca Node MCP và Node CLI khớp oracle #43 tại base ghim. |
| `node --test test/harness/decision-parity/parity.test.js` | 7 qua trên base ghim và 8 qua trên worktree đầu #43 đã áp commit mã. |
| `npm test` | 190 qua, 0 lỗi, 0 bỏ qua trên nhánh ghim. |
| `npm run bench` | Chạy xong 200.000 lượt quyết định Node. |
| `cargo test --locked --manifest-path rust/decision-core/Cargo.toml` | 7 test Rust qua, 0 lỗi. |
| `cargo clippy --locked --manifest-path rust/decision-core/Cargo.toml --all-targets -- -D warnings` | Qua. |
| `cargo fmt --manifest-path rust/decision-core/Cargo.toml -- --check` | Qua. |

Năm ca ưu tiên gồm `sufficient` (buy ô 1 theo chỉ số từ 0), `optional-unknown` (buy ô 0 với hit null), `missing-gold-declines` (hold), `stale-hud-rejection-shape` (hold), và `tie-slot-order` (buy ô 0 dù XP có điểm dương).

## Chạy lại và tiếp quản

```sh
npm ci
node test/harness/decision-parity/run.mjs check
cargo test --locked --manifest-path rust/decision-core/Cargo.toml
node rust/decision-core/tools/compare.mjs
printf '%s\n' '{"gold":null,"level":null,"hp":100,"stage":1,"shop":null}' |
  cargo run --quiet --locked --manifest-path rust/decision-core/Cargo.toml
```

Bắt đầu từ `rust/decision-core/src/lib.rs` và `rust/decision-core/tools/compare.mjs`. Input JSON sai schema trả exit code khác 0. Kết quả unsupported vẫn là JSON hợp lệ để caller offline xử lý. Không có tiến trình nền hoặc yêu cầu dữ liệu đang chờ.
