# Bàn giao Rust MCP schema và công cụ chỉ đọc

- Nhánh `codex/rust-mcp-readonly`
- Trạng thái xong mốc #42
- Codex, 2026-12-04
- Base `c54f4ff910bf9357a3737bf8458e70b2e90324c7`, head của draft #38 trên `cursor/rust-mcp-transport-ff12`
- SHA head được ghi trong draft PR. Oracle Node chạy bằng mã nguồn `013450a6d57ad766401660e6999fa92f99cceb42` có trong base, SDK 1.32.2 và Zod 4.6.7. [Bằng chứng ban đầu ở #42](https://github.com/defu2005/TFT/issues/42#issuecomment-7396798249)

## Nội dung

- Snapshot cả 9 descriptor lấy từ `tools/list` của entry point Node ở profile mặc định. Các schema draft-07 và `execution.taskSupport: "forbidden"` được đối chiếu nguyên vẹn. Bảy tool chưa port có cờ `_meta["defu2005.github.io/supported"] = false` và trả `isError: true` với text `Unsupported tool: <name>`.
- `tft_interest` và `tft_hit_chance` tính độc lập trong probe Rust. Parity gồm kiểu và biên của đối số, lỗi Zod trong `result.isError`, định dạng text và thứ tự khóa bên trong text.
- Bảng odds, pool và caveat dùng profile mặc định, cùng hành vi ép số về số nguyên 32-bit của Node khi tính lãi. Ví dụ `gold=21474836480` trả `interest=-2147483648` và `nextThreshold=-21474836470`.
- Tên probe riêng. `capabilities.tools.listChanged: true` khớp Node trên wire. Danh mục cố định, không phát thông báo thay đổi. Params sai ở lớp JSON-RPC, kể cả yêu cầu tạo task, trả `-32602` ở probe và `-32603` ở Node. JSON hỏng hoặc request hỏng ở lớp framing dùng `-32700` hoặc `-32600` ở probe, Node im lặng.

## Kết quả

Linux 6.18.64 x86_64, rustc 1.83.0, Node v24.22.3. Dữ liệu là fixture replay tổng hợp mặc định và đối số tổng hợp. Đối chiếu trực tiếp hai process, theo ID JSON-RPC và từng byte của nội dung text.

| Lệnh từ gốc repo | Kết quả |
|---|---|
| `npm ci` | Cài từ lockfile hiện có. Cloud dùng cache riêng. |
| `npm test` | 181 đạt, 0 lỗi, 0 bỏ qua |
| `cargo test --locked --manifest-path rust/mcp-transport/Cargo.toml` | 23 đạt, 0 lỗi, 0 bỏ qua, gồm 14 unit và 9 process |
| `cargo test --locked --manifest-path rust/mcp-transport/Cargo.toml --test process_parity` | 9 đạt. So 9 descriptor và 193 phản hồi gọi tool với Node, kiểm thêm 7 tool unsupported và 5 trường hợp params hoặc task. |
| `cargo clippy --locked --manifest-path rust/mcp-transport/Cargo.toml --all-targets -- -D warnings` | Đạt |
| `cargo fmt --manifest-path rust/mcp-transport/Cargo.toml -- --check` | Đạt |

## Giới hạn bàn giao

Windows chưa được xác minh. Base #38 chưa có workflow cho crate. Kiểm lại bằng cùng lệnh `npm ci` và `cargo test` trên Windows khi có runner cho crate. Cập nhật snapshot và bảng profile mặc định qua entry point Node nếu oracle đổi, sau đó chạy lại process test. Không có tiến trình nền hay yêu cầu dữ liệu đang mở.
