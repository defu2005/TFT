# Bàn giao tft_rules offline

- Nhánh `codex/rust-mcp-rules-offline` xếp trên draft #59 tại `e48c41efbf532544dab172755c58551991f65a3a`.
- Node oracle `013450a6d57ad766401660e6999fa92f99cceb42` trên replay tổng hợp. SHA head và kết quả hai runner được ghi trong draft.
- Phạm vi gồm crate MCP và handoff. Dữ liệu mặc định lấy từ bảng luật Rust đã port ở #50 và tệp `src/data/set17.json` của repo qua `include_str!`. Profile đọc từ tệp JSON cục bộ, Node chỉ chạy trong test.

## Wire và cấu hình

`tft_rules` dùng descriptor có sẵn và `arguments: {}`. `--rules`, `--profile` và `--patch` được kiểm trước stdio. Profile ghép bảng base với overlay theo thứ tự phiên bản số và giữ `requested` / `applied`. Các profile tự chọn chỉ áp dụng cho kết quả `tft_rules`. Process test dùng profile đổi kích thước để chứng minh danh mục và dải đối số của `tft_hit_chance` vẫn theo profile mặc định. Sáu tool khác tiếp tục báo unsupported.

`--set17-file` cho phép đọc bản Set 17 cục bộ mỗi lần gọi. Đường dẫn chỉ đến từ đối số khởi động. Lỗi Set 17 nằm trong `set17.error` bên trong kết quả thành công. Chuỗi chẩn đoán chi tiết phụ thuộc parser và OS. Thử nghiệm đối chiếu cấu trúc và dấu hiệu ổn định `ENOENT` hoặc `JSON`. Lỗi cấu hình hoặc profile trả mã 1 và stdout rỗng. Các biến môi trường của coach và đối số production vẫn bị chặn.

Profile Rust yêu cầu bảng dày, patch là object theo chỉ số và mỗi thành phần version là số nguyên an toàn. Rust từ chối khoảng trống trong mảng, khóa trùng sau khi chuẩn hóa chỉ số và coercion kiểu của JavaScript. Các trường hợp đó nằm ngoài cấu hình chuẩn đã kiểm ở #59. Số trong text dùng `ryu-js` để giữ định dạng `JSON.stringify`, gồm cả số nguyên biểu diễn ở dạng IEEE-754 và số rất nhỏ.

## Kiểm thử

- Bảy cấu hình rules/profile thành công và một Set 17 cục bộ hợp lệ được so từng byte với Node.
- Mười lỗi cấu hình khi khởi động và hai lỗi Set 17 được so trạng thái/shape và phần chẩn đoán ổn định.
- Suite giữ đối chiếu 193 phản hồi của hai phép tính, ca invalid args hiện có và schema của cả danh mục. Số test kỳ vọng là 14 unit và 13 process mỗi OS.

```sh
git diff --exit-code 013450a6d57ad766401660e6999fa92f99cceb42 HEAD -- src package.json package-lock.json
npm ci --no-audit --no-fund
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --lib --bins
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --test process_parity
cargo +1.83.0 clippy --locked --manifest-path rust/mcp-transport/Cargo.toml --all-targets -- -D warnings
```
