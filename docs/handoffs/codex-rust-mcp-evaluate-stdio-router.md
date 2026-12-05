# Bàn giao router stdio thử nghiệm cho tft_evaluate_state

- Base #76 `576115452e2eb9777023cd45268dd7a5dbee8163`
- Decision-core #54 `ee60172b791cfe73049050757ad1c7b9cf559079`
- Node oracle `013450a6d57ad766401660e6999fa92f99cceb42`
- Nhánh `codex/rust-mcp-evaluate-stdio-router`. Draft ghi SHA head và kết quả runner.

`router.mjs` nằm trong harness test và yêu cầu `TFT_SOURCE=replay`. Mỗi phiên có một process Node chạy entry point ghim. Router chuyển dòng JSON-RPC ngoài lát trực tiếp đến stdin của Node cùng cấu hình phiên. Phản hồi Node được chuyển nguyên từng dòng stdout. Router gọi adapter #76 cho evaluate buy/hold đủ điều kiện ở cấu hình mặc định. Mọi fixture expected chỉ được đọc trong test.

- Sáu fixture buy/hold mặc định đi qua adapter Rust. Test so toàn bộ envelope và text với Node trực tiếp và fixture #75.
- Mười ca XP/roll/sell thắng, schema sai hoặc cấu hình rules/profile đi qua Node thật. Test so từng byte của frame chuyển tiếp với Node trực tiếp, gồm ID, `isError` và text. Fixture custom minh họa việc level 12 được chấp nhận và cost vượt cap bị từ chối theo đúng profile.
- Initialize, tools/list, ping, tft_interest, tft_rules và tên tool lạ được kiểm trên cả ba nhóm cấu hình. Tools/list tiếp tục phản ánh Node, gồm descriptor theo profile.
- Ca đường dẫn CLI không tồn tại xác minh có lỗi khởi chạy adapter. Router trả đúng một frame của Node cho ID số 42. Test đếm toàn bộ frame và so nguyên dòng với Node trực tiếp.

Đây là router thử nghiệm chạy trong test, dispatcher và cấu hình production giữ nguyên. Kết quả chỉ bao phủ phiên replay và các fixture đã khóa. Tích hợp production cần quyền sở hữu lifecycle của backend MCP, cấu hình server đáng tin cậy và kiểm chứng timeout, hủy request, backpressure và định tuyến ngoài lát trong phiên thật.

## Tái lập

Workflow parity dựng CLI ghim trên Ubuntu và Windows như #76. Đặt `$binary` thành đường dẫn CLI đã dựng theo [handoff #76](codex-rust-mcp-evaluate-adapter-harness.md), sau đó chạy từ gốc repo đã cài `npm ci`.

```sh
TFT_EVALUATE_TRACE_BIN="$binary" node --test rust/mcp-transport/tests/evaluate_oracle/router.test.mjs
TFT_EVALUATE_TRACE_BIN="$binary" node --test rust/mcp-transport/tests/evaluate_oracle/adapter.test.mjs rust/mcp-transport/tests/evaluate_oracle/router.test.mjs
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --lib --bins
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --test process_parity
```
