# mcp-transport

Transport MCP qua stdio cho mốc sau của runtime Rust. Crate này kiểm framing, phiên, JSON-RPC và `tools/list`. Nó không phải `tft-coach`, không đọc nguồn trận, và không chạy engine.

Binary `mcp-transport-probe` cố định `serverInfo.name` là `tft-mcp-transport-probe`. Không có cờ để đổi tên thành `tft-coach`. Process thoát mã 2 nếu thấy biến nguồn của coach (`TFT_SOURCE`, `TFT_REPLAY`, `TFT_CAPTURE`, `TFT_PROFILE_FILE`, `TFT_RULES`, `TFT_SET_FILE`, `TFT_AUTO_LINE`) hoặc đối số `--production` / chứa `tft-coach`.

## Protocol đã bám

Đối chiếu với `@modelcontextprotocol/sdk` 1.32.2 (khóa trong `package-lock.json` của repo) và `src/mcp/server.js` trên master. Framing là dòng UTF-8 kết thúc bằng `\n` (`\r` cuối dòng bị bỏ), không dùng `Content-Length`. Giới hạn buffer 10 MiB, cùng hằng của SDK.

Phiên bản hỗ trợ, đúng danh sách SDK: `2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`, `2024-10-07`. Bản client không nằm trong danh sách được trả lời bằng `2025-11-25`.

`id` hợp lệ là chuỗi hoặc số nguyên trong khoảng safe integer của JavaScript. Response lặp lại đúng `id`.

## Điểm nối cho engine sau

`ToolCatalog::tools` trả tên, title, mô tả và `inputSchema`. `Session` không có method gọi tool. Engine sau implement trait này; transport không nhập `decide` hay hồ sơ set.

`Session::require_acknowledged(true)` từ chối request khác `initialize` và `ping` cho tới `notifications/initialized`. Probe để tắt, vì stdio Node không chặn. Phase vẫn được ghi: `Connected`, `InitializeResponded`, `Acknowledged`, `Closed`.

## Parity đã kiểm với Node

Cùng byte gửi tới `node src/mcp/server.js` (`TFT_SOURCE=replay`) và probe. So sánh JSON đã parse. Thứ tự khóa trong object không được coi là parity: probe xếp khóa theo kiểu `serde_json` mặc định.

| Hạng mục | Kết quả |
|---|---|
| Framing `\n` / `\r\n`, stdout chỉ là JSON-RPC | Khớp. Banner nằm trên stderr |
| `initialize`: `protocolVersion`, `capabilities.tools.listChanged` | Khớp |
| `serverInfo` | Node `tft-coach` `0.1.0`. Probe `tft-mcp-transport-probe` `0.1.0` |
| `notifications/initialized` | Cả hai không trả frame. Probe ghi phase |
| `tools/list`: tên, title, mô tả, thứ tự 9 tool | Khớp bản không hồ sơ |
| `inputSchema`, `$schema`, `execution.taskSupport` | Không port. Probe để schema object rỗng. Node có schema zod và `execution.taskSupport = forbidden` |
| `ping` | Khớp, `result` là `{}`, `id` chuỗi được giữ |
| Method lạ | Khớp `-32601` `Method not found`, đối chiếu theo `id` vì Node có thể trả lời lệch thứ tự khi nhiều request tới cùng lúc |
| EOF giữa frame | Khớp: thoát 0, stdout không có frame |
| Dòng trống | Khớp: bỏ qua |

## Khác Node, cố ý

SDK Node nuốt JSON hỏng và request không qua schema (không có frame trên stdout). Probe trả lỗi JSON-RPC chuẩn:

| Tình huống | Node 1.32.2 | Probe |
|---|---|---|
| JSON hỏng | im lặng | `-32700` Parse error, `id` null |
| Request không hợp lệ, kể cả field thừa | im lặng | `-32600` Invalid Request |
| `initialize` thiếu params | `-32603` (chữ zod) | `-32602` Invalid params |
| `tools/list` với `cursor` không phải chuỗi | `-32603` | `-32602` |
| `tools/call` | result `isError` của tool | `-32601`, không có `result` |

## Chưa có

- `tools/call` và mọi quyết định engine (`hold` / `buy` / `xp` / `roll` / `sell`)
- Schema zod, hồ sơ set, `TFT_RULES`, pagination thật (`nextCursor`)
- `resources`, `prompts`, `logging`, sampling, tasks, roots, elicitation
- Notification `notifications/tools/list_changed` (capability `listChanged: true` chỉ để khớp lời quảng cáo của Node sau `registerTool`)
- Đóng gói release, Windows, hay đường chạy production

## Chạy test

Từ gốc repo, sau `npm ci` (chỉ để có SDK Node làm đối chứng, không sửa `package.json`):

```bash
cargo test --manifest-path rust/mcp-transport/Cargo.toml
```

Process test spawn `node src/mcp/server.js`. Log replay nằm trong thư mục tạm và không được commit.
