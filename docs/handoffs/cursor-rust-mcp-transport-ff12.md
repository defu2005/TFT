# Bàn giao: Rust MCP stdio

- Nhánh: `cursor/rust-mcp-transport-ff12`
- Base: `013450a6d57ad766401660e6999fa92f99cceb42` (`origin/master`)
- Commit mã: SHA head ghi trong mô tả PR sau khi đẩy. Cây test là crate `rust/mcp-transport/` trên nhánh này.
- Agent: Cursor Grok 4.7
- Ngày: 2026-12-03
- Trạng thái: xong mốc transport, draft PR, chưa merge

## Mục tiêu

Có transport MCP stdio kiểm thử được, đối chiếu thông điệp với server Node trên master, không port quyết định engine và không mở đường chạy giả production.

## Đã xong

- Crate mới `rust/mcp-transport/`: framing dòng `\n`, parse `id`, lỗi JSON-RPC chuẩn, `initialize` / `notifications/initialized`, `ping`, `tools/list`.
- Trait `ToolCatalog` là điểm nối hẹp. Không có `tools/call`.
- Binary `mcp-transport-probe` mang tên `tft-mcp-transport-probe`. Thoát mã 2 nếu có biến nguồn của coach hoặc đối số `--production`.
- Process test spawn `node src/mcp/server.js` với `TFT_SOURCE=replay` và so với probe.
- Không sửa `src/mcp/`, `package.json`, `package-lock.json`, engine, `rust/economy-sim` (chưa có trên master), nhánh native, hay benchmark VOD.

## Kết quả đo

Dữ liệu đối chiếu là protocol trên fixture replay tổng hợp của repo (`TFT_SOURCE=replay`), không phải trận live, không có nhãn tay. Đây không phải độ chính xác quyết định.

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Crate test | rustc 1.83.0, Node v22.23.5, SDK `@modelcontextprotocol/sdk` 1.32.2 | `cargo test --manifest-path rust/mcp-transport/Cargo.toml` | 21 test (14 trong crate, 7 process) | 21 pass, 0 fail | Linux 6.12.113+ x86_64. Cần `npm ci` sẵn để process test thấy SDK. `cargo clippy --all-targets -- -D warnings` sạch. |

Process test khóa: `protocolVersion` và `capabilities` khớp Node; 9 tool khớp tên, title, mô tả; `ping` và method lạ khớp; EOF giữa frame cả hai thoát 0 và stdout rỗng; JSON hỏng thì Node im, probe trả `-32700`/`-32600`; `initialize` thiếu params và `cursor` không phải chuỗi thì Node `-32603`, probe `-32602`; `tools/call` của probe là `-32601` và không có `result`.

## Đang chạy

Không có tiến trình nền.

## Chưa xong / bị chặn

- Chưa chạy trên Windows. Phiên này chỉ Linux.
- Chưa port schema zod, `execution.taskSupport`, `tools/call`, resources, prompts, logging, tasks.
- Chưa nối engine Rust. `rust/economy-sim` không có trên master.
- Không thêm workflow CI, để khỏi đụng baseline của PR #22.

## Yêu cầu dữ liệu

- Không gửi yêu cầu dữ liệu. Không cần fixture mới.

## Quyết định đã chốt

- Probe không mang tên `tft-coach` và không đọc `TFT_SOURCE`.
- Lỗi JSON-RPC của probe theo mã chuẩn, kể cả chỗ SDK Node trả `-32603` hoặc nuốt frame hỏng.
- `tools/list` trước `initialize` vẫn được trả lời, giống stdio Node. Phase vẫn được ghi. `Session::require_acknowledged(true)` là cửa chặt cho engine sau, probe không bật.
- `inputSchema` của probe là object rỗng. Không chép biên cost/level từ engine.

## Rủi ro và giả định

- Danh mục tool là chữ trong `src/mcp/tools.js` lúc không có hồ sơ. Đổi tool Node mà không sửa catalog sẽ làm process test đỏ.
- Capability `tools.listChanged: true` chỉ để khớp lời quảng cáo của Node. Probe không gửi `notifications/tools/list_changed`.
- Thứ tự khóa JSON không được đối chiếu.

## Cách tiếp tục

1. `git status --short --branch` và đọc PR draft của nhánh.
2. `npm ci` ở gốc repo nếu chưa có `node_modules`, rồi `cargo test --manifest-path rust/mcp-transport/Cargo.toml`.
3. Đọc `rust/mcp-transport/README.md` và `rust/mcp-transport/src/session.rs` trước khi nối engine.
