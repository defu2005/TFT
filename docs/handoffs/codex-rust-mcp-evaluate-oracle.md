# Bàn giao oracle MCP đầy đủ cho tft_evaluate_state

- Base #71 `c36bcc56e7d77f013111dafeae0016457575243d`
- Node oracle `013450a6d57ad766401660e6999fa92f99cceb42`
- Comparator #54 `86f068ca063c3e18fe26e58dee037427861efe29`
- Nhánh `codex/rust-mcp-evaluate-oracle`. Draft ghi head và kết quả runner.

## Fixture đã khóa

`rust/mcp-transport/tests/evaluate_oracle/cases.json` dùng các ca synthetic từ manifest và các ca bổ sung của comparator #54, cùng các probe riêng cho schema và cấu hình server. `profile.json` là profile synthetic một cost có level 12 và patch đổi pool. `expected.json` ghi hai descriptor được lấy từ `tools/list` và 16 frame `tools/call` nguyên vẹn từ Node stdio. Nhóm rules dùng đúng descriptor mặc định. Harness chạy bằng replay tổng hợp, log tạm và đối chiếu theo ID. Test so cả envelope, hiện diện hoặc vắng mặt của `isError`, và byte UTF-8 của `content[0].text`, gồm thứ tự toàn bộ ứng viên.

| Nhóm | Ca được khóa | Chờ nối adapter sau |
|---|---|---|
| Mặc định buy/hold | `sufficient`, `tie-slot-order`, `optional-unknown`, `missing-gold-declines`, `buy-before-roll`, `unknown-fields-stripped` | So payload hoàn chỉnh của adapter, gồm lý do, caveats, trace XP/roll/sell cạnh tranh, nullable và cách bỏ trường lạ. |
| Mặc định, lỗi schema | Shop sai độ dài, nhiều field lỗi theo thứ tự Zod, level 12 vượt cap mặc định | So `result.isError` và text validation. |
| Hành động ngoài lát mặc định | XP, roll và sell thắng, gồm ca level mặc định để đối chiếu `guideLevels` | Xác minh bộ định tuyến trả frame nguyên vẹn từ Node khi decision-core báo ngoài phạm vi. |
| Rules/profile phía server | `guideLevels` đổi kết quả, profile patch chấp nhận level 12, profile hẹp từ chối cost ngoài cap | Xác minh đường fallback dùng đúng cấu hình server, descriptor và validation tương ứng. |

`evaluate_node_stdio_matches_full_descriptor_and_wire_fixture` chỉ xác minh Node so với fixture. `evaluate_probe_advertises_and_returns_unsupported` khóa trạng thái unsupported hiện tại của Rust. Adapter MCP đầy đủ và router fallback vẫn là điều kiện để bật tool trên Rust. #44 sở hữu decision-core. Draft này chỉ gồm tests, fixture và bàn giao MCP.

## Tái lập Linux và Windows

Chạy ở gốc repo với Node 24.22.3 và Rust 1.83.0. Workflow parity hiện có kiểm pin trước khi chạy.

```sh
git diff --exit-code 013450a6d57ad766401660e6999fa92f99cceb42 HEAD -- src package.json package-lock.json
npm ci --no-audit --no-fund
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --test process_parity evaluate_oracle
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --lib --bins
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --test process_parity
```

Để lấy bản ghi cho review, đặt `TFT_EVALUATE_ORACLE_CAPTURE` thành đường dẫn tạm của người chạy rồi dùng lệnh lọc `evaluate_node_stdio_matches_full_descriptor_and_wire_fixture` trong suite trên. Trong PowerShell dùng `$env:TFT_EVALUATE_ORACLE_CAPTURE = Join-Path $env:TEMP 'tft-evaluate-oracle.json'`. Test vẫn so fixture đã commit và báo fail khi bản ghi mới khác. Đọc diff trước khi chấp nhận thay đổi oracle.
