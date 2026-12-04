# Bàn giao hợp đồng cấu hình `tft_rules`

- Nhánh `codex/rust-mcp-rules-contract` xếp trên draft #50 tại `b83a700e3ec059bb8fd4ed88d4ae87b4eed5c53d`.
- Oracle Node `013450a6d57ad766401660e6999fa92f99cceb42`, chạy `src/mcp/server.js` trong chế độ replay tổng hợp.
- Draft PR ghi SHA head và kết quả từng runner. Dispatcher và registry Rust giữ nguyên. `tft_rules` tiếp tục trả `Unsupported tool`.

## Contract quan sát được

`tools/list` mô tả `tft_rules` bằng schema object rỗng draft-07 và `execution.taskSupport: "forbidden"` trong các cấu hình test. Gọi với `arguments: {}` trả một phần tử `content` kiểu `text`, chứa JSON in hai dấu cách theo thứ tự trường của handler.

| Đầu vào cấu hình Node | Phản hồi |
|---|---|
| Mặc định | `rules: null`, `profile: null`, `maxCost: 5`, bảng odds, pool và số tướng mặc định, mốc level `[0,2,4,6,8,8,9,9]`. `buyXpCost: 4`, `rerollCost: 2`, `maxInterest: 5`, `verified: false`. |
| `TFT_RULES=guideLevels` | Trả object ba cờ với `guideLevels: true`. Mốc level là `[0,2,4,6,7,8,9,9]`. |
| `TFT_RULES` với `keepInterest` và `earlyLevel` | Các cờ được phản ánh trong `rules`. Khoảng trắng, mục trống và tên lặp được chấp nhận. Bảng level giữ mặc định khi thiếu `guideLevels`. |
| Profile tổng hợp, bỏ `TFT_PATCH` | Dùng base và mọi overlay theo thứ tự phiên bản số. Fixture khai báo ngược `16.20` rồi `16.9`. Response báo `requested: null`, `applied: "16.20"` cùng odds, pool và số tướng đã ghi đè. |
| Profile tổng hợp với `TFT_PATCH=16.10` và `TFT_RULES=keepInterest,guideLevels` | Chỉ áp dụng overlay `16.9`. Response giữ `requested: "16.10"`, dùng bảng level guide và trả caveat theo profile. |
| Profile tổng hợp với `TFT_PATCH=16.8` | Dùng base và các bảng mặc định thừa kế. Response giữ `requested: "16.8"`, `applied: null`, caveat ghi “bản áp dụng không có”. |

`set17` được đọc và chiếu thành `set`, `name`, `championCount`, `traitCount`, `championsByCost` và `note`. Dữ liệu chuẩn trong pin cho Set 17, 77 tướng, 43 trait, `[16,13,14,14,10]` theo cost. Bảng này độc lập với profile tùy chọn.

Tên rule lạ, patch thiếu profile, profile thiếu hoặc JSON hỏng, profile thiếu `set`, bảng sai kích thước và nhãn patch sai đều làm Node thoát mã 1 trước MCP. Stderr chứa nguyên nhân và stdout rỗng. Lỗi đọc hoặc parse `set17.json` được trả trong `set17.error` bên trong kết quả tool thành công. Chuỗi lỗi tệp chứa đường dẫn và thông báo của OS, nên test chỉ khóa các phần ổn định. Fixture preload chỉ can thiệp lần đọc tệp này trong process test.

## Phần cần triển khai nếu port sau

| Nguồn đã ghim | Hành vi cần giữ |
|---|---|
| [`src/app.js`](https://github.com/defu2005/TFT/blob/013450a6d57ad766401660e6999fa92f99cceb42/src/app.js#L24-L55) | Parse `TFT_RULES` theo ba cờ và phân biệt không chọn cờ với object các cờ. |
| [`src/app.js`](https://github.com/defu2005/TFT/blob/013450a6d57ad766401660e6999fa92f99cceb42/src/app.js#L94-L98) và [`src/data/profileFile.js`](https://github.com/defu2005/TFT/blob/013450a6d57ad766401660e6999fa92f99cceb42/src/data/profileFile.js) | Đọc profile, ghép base và overlay, so sánh version theo số, kiểm khóa và giá trị, giữ `requested`/ `applied`. |
| [`src/data/profile.js`](https://github.com/defu2005/TFT/blob/013450a6d57ad766401660e6999fa92f99cceb42/src/data/profile.js) và [`src/data/rules.js`](https://github.com/defu2005/TFT/blob/013450a6d57ad766401660e6999fa92f99cceb42/src/data/rules.js) | Ba bảng mặc định, hai bảng level, các hằng số. Nếu profile đổi `maxCost` hoặc độ dài odds, Node cũng dùng chúng cho schema của các tool khác. |
| [`src/mcp/tools.js`](https://github.com/defu2005/TFT/blob/013450a6d57ad766401660e6999fa92f99cceb42/src/mcp/tools.js#L72-L85), [handler `tft_rules`](https://github.com/defu2005/TFT/blob/013450a6d57ad766401660e6999fa92f99cceb42/src/mcp/tools.js#L182-L205) và [`src/data/set17.json`](https://github.com/defu2005/TFT/blob/013450a6d57ad766401660e6999fa92f99cceb42/src/data/set17.json) | Định dạng wire, caveat, phép chiếu Set 17 và vị trí biểu diễn lỗi tệp. `TFT_SET_FILE` thuộc autoline, khác tệp tham chiếu Set 17 cố định. |

Đề xuất cho lát sau là một loader Rust nhận cấu hình nhập rõ lúc khởi động offline gồm ba cờ, đường dẫn profile tùy chọn và patch. Loader kiểm và resolve profile trước khi mở stdio, rồi truyền dữ liệu đã resolve vào provider chỉ đọc. Set 17 có thể đi qua provider tệp cục bộ nhận đường dẫn lúc khởi động và đọc khi gọi để giữ hành vi lỗi. Các đối số MCP giữ dạng object rỗng. Bộ test mới dùng Node làm oracle. Runtime Rust chỉ cần JSON và tệp cục bộ, độc lập với coach, nguồn trận, game client và module Node. Cần chốt cách xử lý caveat mặc định, chuỗi lỗi có đường dẫn và tác động của profile lên schema các tool khác trước khi bật dispatcher.

## Tái lập

Fixture tối thiểu `rust/mcp-transport/tests/rules_oracle/profile.json` chứa một bảng base và hai overlay tổng hợp. Test tạo profile lỗi và tệp log trong thư mục tạm. Workflow `rust-mcp-parity` hiện có chạy trên Ubuntu 24.04 và Windows Server 2022 x64, với Node 24.22.3 và Rust 1.83.0.

```sh
git diff --exit-code 013450a6d57ad766401660e6999fa92f99cceb42 HEAD -- src package.json package-lock.json
npm ci --no-audit --no-fund
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --lib --bins
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --test process_parity
```

Suite gồm 14 unit test và 12 process test. Ba test oracle mới bao phủ sáu cấu hình thành công, bảy lỗi khởi động và hai lỗi Set 17. Test unsupported gửi payload hợp lệ cho đủ bảy tool. Các ca invalid args hiện có nằm trong cùng suite.
