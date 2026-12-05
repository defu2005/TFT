# Bàn giao vòng đời router stdio thử nghiệm

- Base #77 `06a70a7745f3f52030098f6f13974b2252856e73`, xếp trên #76 `576115452e2eb9777023cd45268dd7a5dbee8163`
- Decision-core #54 `ee60172b791cfe73049050757ad1c7b9cf559079`
- Node oracle `013450a6d57ad766401660e6999fa92f99cceb42`
- Nhánh `codex/rust-mcp-stdio-lifecycle`. Draft ghi SHA head và kết quả runner.

## Hành vi trong harness

| Tình huống | Kết quả |
|---|---|
| Node đóng khi request đang chờ | Trả JSON-RPC `-32603` với `Node backend closed` một lần cho từng ID do Node xử lý, kể cả request mới cần Node sau khi backend đóng. Bỏ frame bị cắt giữa dòng. |
| Node không trả lời trước deadline | Trả một lỗi `Node backend timed out` và bỏ phản hồi đến muộn theo ID. Tuyến Node không được gọi lại cho request đó. |
| CLI thoát lỗi hoặc treo | Đợi child kết thúc rồi chuyển nguyên request một lần sang Node nếu phiên vẫn mở. Mặc định deadline xử lý CLI là 5 giây. CLI treo bị dừng bằng `SIGKILL`. |
| Client đóng stdin khi còn request | Giữ stdout mở và cho request một cửa sổ drain tối đa 5 giây mặc định. Hết hạn trả `Router input closed before response` cho các ID còn chờ, hủy CLI, dừng Node và đợi đóng cả hai child. |
| Kênh stdout báo lỗi | Ngừng gửi frame, hủy công việc còn chờ và dọn child. |
| Router nhận SIGTERM hoặc SIGINT | Ngừng nhận request ngay. Hủy CLI, dừng Node và đợi cả hai child đóng. Stdout còn mở thì trả một lỗi `-32603` cho mỗi ID còn chờ. Mã thoát lần lượt là 143 và 130. |

Fixture stub chạy trong child thật trên hai OS. Test đợi tín hiệu stub đã nhận request và ghi PID trước khi ngắt phiên. Sau khi router thoát, test kiểm tra PID của các child liên quan đã biến mất. Ca timeout Node gửi lại phản hồi muộn để khóa việc bỏ frame trùng. Các test adapter, router happy path và Node oracle thật của #77 tiếp tục chạy.

Regression Linux đợi marker `node-holding` và `trace.pid` trước khi gửi tín hiệu chỉ tới PID router. Trên head trước bản sửa, SIGTERM làm router thoát trong khi PID CLI còn sống. Sau sửa, cả SIGTERM và SIGINT trả đúng một frame lỗi mỗi ID, không mở fallback mới và dọn đủ hai PID trước khi thoát. Windows chạy năm ca lifecycle chung, gồm EOF và dọn child. Hai ca POSIX được skip có lý do vì gửi tín hiệu tới PID trên Windows không đi qua handler POSIX như Linux.

Phạm vi là lifecycle của harness, dispatcher và production giữ nguyên. Để đưa vào production cần chốt giao diện tạo và hủy backend, ngân sách deadline/EOF, giới hạn request đồng thời, MCP cancellation từ client và mã lỗi phân biệt backend timeout, disconnect và shutdown.

## Tái lập

Dựng CLI ghim theo [handoff #76](codex-rust-mcp-evaluate-adapter-harness.md). Chạy từ gốc repo đã cài `npm ci`. Suite lifecycle dùng stub Node nên có thể chạy riêng trước khi dựng CLI.

```sh
node --test rust/mcp-transport/tests/evaluate_oracle/router-lifecycle.test.mjs
TFT_EVALUATE_TRACE_BIN="$binary" node --test rust/mcp-transport/tests/evaluate_oracle/adapter.test.mjs rust/mcp-transport/tests/evaluate_oracle/router.test.mjs rust/mcp-transport/tests/evaluate_oracle/router-lifecycle.test.mjs
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --lib --bins
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --test process_parity
```
