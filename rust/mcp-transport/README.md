# mcp-transport

Probe MCP qua stdio cho runtime Rust. Binary dùng tên `tft-mcp-transport-probe` và thoát mã 2 nếu thấy biến nguồn của coach (`TFT_SOURCE`, `TFT_REPLAY`, `TFT_CAPTURE`, `TFT_PROFILE_FILE`, `TFT_PATCH`, `TFT_RULES`, `TFT_SET_FILE`, `TFT_AUTO_LINE`) hoặc đối số `--production` hay đối số chứa `tft-coach`.

## Protocol

Framing là dòng UTF-8 kết thúc bằng LF, chấp nhận CRLF và dùng giới hạn buffer 10 MiB như SDK Node 1.32.2. Stdout dành cho JSON-RPC. ID hợp lệ là chuỗi hoặc số nguyên an toàn theo JavaScript.

`initialize` hỗ trợ `2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05` và `2024-10-07`. Phiên bản lạ được thương lượng về `2025-11-25`. Probe công bố `capabilities.tools.listChanged: true` để khớp Node. Danh mục cố định và probe không gửi `notifications/tools/list_changed`.

`Session::require_acknowledged(true)` yêu cầu `notifications/initialized` trước khi xử lý các request ngoài `initialize` và `ping`. Probe dùng chế độ mặc định của stdio Node và vẫn theo dõi phase.

## Schema và tool

`tools/list` giữ đủ 9 descriptor theo thứ tự của `node src/mcp/server.js` tại `013450a6d57ad766401660e6999fa92f99cceb42` với profile mặc định. Snapshot `src/node_tools.json` chứa JSON Schema draft-07, title, mô tả và `execution.taskSupport: "forbidden"` của Node.

- `tft_interest` trả `gold`, `interest` và `nextThreshold`. Phép ép 32-bit có dấu trong Node được giữ cho cả số vàng lớn.
- `tft_hit_chance` dùng bảng odds và pool mặc định, 5 ô shop và làm tròn tới ba chữ số thập phân. Kết quả gồm `hitChance` và `caveat`.
- `tft_rules` trả bảng luật, cấu hình đã áp dụng và tóm tắt Set 17 từ dữ liệu cục bộ.
- `tft_recent_decisions` trả phần đuôi snapshot JSONL cục bộ, mới nhất trước.
- Năm tool còn lại có `_meta["defu2005.github.io/supported"] = false` trong danh mục. Khi được gọi, chúng trả `result.isError: true` với text `Unsupported tool: <name>`.

Hai phép tính trả kết quả với đúng định dạng `content[0].text` của Node. Đối số bên trong object được kiểm theo kiểu, biên và thứ tự lỗi của Zod. Đối số thừa được bỏ qua như Node. Tool không có trong danh mục trả lỗi MCP `Tool <name> not found`.

## Cấu hình offline cho `tft_rules`

Gọi tool bằng `arguments: {}`. Cấu hình vào lúc khởi động probe qua đối số dòng lệnh.

```bash
cargo run --locked --manifest-path rust/mcp-transport/Cargo.toml --bin mcp-transport-probe -- --rules guideLevels --profile ./profile.json --patch 16.10
```

Probe đọc JSON-RPC qua stdin dạng pipe. `--rules` nhận danh sách cờ phân cách bằng dấu phẩy gồm `keepInterest`, `earlyLevel` và `guideLevels`. `--profile` nhận tệp JSON base/patch. Bỏ `--patch` để áp dụng mọi patch theo thứ tự phiên bản. Có thể bỏ cả `--rules` và `--profile` để dùng bảng mặc định. `--set17-file` thay thế dataset Set 17 nhúng từ repo bằng tệp cục bộ, được đọc mỗi lần gọi.

Profile sai hoặc cờ lạ làm probe thoát mã 1 trước khi phục vụ MCP. Lỗi đọc hay parse Set 17 xuất hiện trong `set17.error` của kết quả tool. Profile offline chỉ tác động `tft_rules`. Hai phép tính tiếp tục dùng bảng và giới hạn của profile mặc định. Probe không cần Node để chạy. Node chỉ dùng cho đối chiếu trong test.

## Snapshot offline cho `tft_recent_decisions`

Truyền `--decision-log ./decisions.jsonl` khi khởi động probe. Probe mở tệp chỉ đọc một lần trước khi nhận request MCP. Bỏ tùy chọn này hoặc dùng đường dẫn đến tệp chưa tồn tại để trả `entries: []`. Lỗi I/O khác làm probe thoát mã 1 trước stdio. Node vẫn phục vụ lịch sử do coach ghi và cập nhật trong phiên.

Tool nhận `arguments: {}` mặc định 20 bản ghi, hoặc `{"limit": 1}` đến `{"limit": 200}`. Probe chọn 200 dòng không rỗng cuối sau khi tách theo LF rồi bỏ các dòng JSON hỏng. Dòng trống CRLF còn ký tự CR nên chiếm một chỗ trong cửa sổ. Nội dung record giữ các trường lạ. Đổi tệp sau khởi động có hiệu lực ở phiên probe tiếp theo.

## Khác biệt JSON-RPC có chủ ý

| Tình huống | Node SDK 1.32.2 | Rust probe |
|---|---|---|
| JSON hỏng | Im lặng | `-32700`, ID null |
| Request không hợp lệ, kể cả field thừa ở envelope | Im lặng | `-32600` |
| Params sai của `initialize`, `tools/list` hoặc `tools/call` | `-32603` cho lỗi schema ở handler | `-32602` |
| `tools/call` với `task` | `-32603` | `-32602` |

Method lạ trả `-32601`. Probe hỗ trợ `initialize`, `notifications/initialized`, `ping`, `tools/list` và `tools/call` cho bốn tool chỉ đọc trên. Probe không có resources, prompts, logging MCP, sampling, roots, elicitation, tasks hay pagination. Nguồn trận, cache, ghi log quyết định và engine thuộc runtime production.

## Chạy test

Chạy từ gốc repo. Process test dùng Node, Rust probe và fixture replay tổng hợp có sẵn. Log replay được ghi vào thư mục tạm.

```bash
npm ci
cargo test --locked --manifest-path rust/mcp-transport/Cargo.toml
cargo test --locked --manifest-path rust/mcp-transport/Cargo.toml --test process_parity
```

Process test so JSON-RPC theo ID vì Node có thể đổi thứ tự phản hồi. Kết quả thành công được so từng byte trong nội dung text. Lỗi tệp Set 17 được so phần ổn định của thông báo và vị trí trong kết quả.
