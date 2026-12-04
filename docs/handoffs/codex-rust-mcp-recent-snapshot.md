# Bàn giao tft_recent_decisions từ snapshot offline

- Base #67 `a2a57ce518ab776037835c784c2ef34041c75548`
- Oracle Node `013450a6d57ad766401660e6999fa92f99cceb42`
- Nhánh `codex/rust-mcp-recent-snapshot`. Draft ghi SHA head và kết quả runner.

Probe nhận `--decision-log <path>` và chỉ đọc JSONL một lần lúc khởi động. Khi bỏ tùy chọn hoặc tệp thiếu, snapshot rỗng và không tạo thư mục hay tệp. Các lỗi I/O khác kết thúc với mã 1 trước khi mở MCP. Node vẫn xử lý log realtime. Runtime Rust không cần Node, engine hay live provider.

`tools/list` giữ descriptor Node. `tools/call` giữ mặc định `limit=20`, giới hạn nguyên từ 1 đến 200, lỗi Zod đã đối chiếu, bỏ qua đối số lạ và trả mới nhất trước. Loader lấy 200 dòng không rỗng cuối trước parse, do đó dòng JSON hỏng hay dòng chỉ chứa CR vẫn chiếm chỗ. Kết quả text giữ cả trường lạ và thứ tự khóa của bản ghi JSON thông thường, gồm khóa chỉ số được sắp theo quy tắc JavaScript. Bật `serde_json/preserve_order` và khóa indexmap tương thích Rust 1.83.0. Những giá trị nằm ngoài biểu diễn JSON của Rust, ví dụ số parse thành Infinity hoặc surrogate đơn lẻ, được bỏ qua như dòng hỏng.

Process parity dùng fixture tổng hợp tự tạo. Hai biến thể LF/CRLF cùng có 205 record, một dòng trống và một dòng rách. Kết quả `limit=200` lần lượt có 199 và 198 record. Test cũng so mặc định, limit sai, đối số và tool lạ, snapshot thiếu hoặc là thư mục, và gửi hai request với một lần đổi tệp ở giữa để kiểm snapshot bất biến. Probe Linux chạy cục bộ; CI matrix hiện có dùng Ubuntu và Windows.

```sh
git diff --exit-code 013450a6d57ad766401660e6999fa92f99cceb42 HEAD -- src package.json package-lock.json
npm ci --no-audit --no-fund
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --lib --bins
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --test process_parity
cargo +1.83.0 clippy --locked --manifest-path rust/mcp-transport/Cargo.toml --all-targets -- -D warnings
```
