# Bàn giao thử nghiệm adapter tft_evaluate_state

- Base #75 `7d398a87969cf41d11112092091637eb4c0c1c2e`
- Decision-core #54 `3c045524d7bc12ebdb6c66c7d7147f27ab11955e`
- Node oracle `013450a6d57ad766401660e6999fa92f99cceb42`
- Nhánh `codex/rust-mcp-evaluate-adapter-harness`. Draft ghi SHA head và kết quả runner.

## Phạm vi bằng chứng

`adapter.mjs` dùng Zod và input schema mặc định từ Node để lọc trường lạ và áp default. Trạng thái đã qua schema đi vào CLI #54 với `--trace`. Prototype dựng câu lý do, caveat, factors và thứ tự khóa từ quyết định và trace thật. `adapter.test.mjs` chỉ đọc expected để đối chiếu sau khi dựng frame. Sáu fixture buy/hold mặc định khớp envelope và từng byte của `content[0].text`, gồm ca hòa điểm, unknown/null, thứ tự trace, trường lạ và mua trước roll.

Mười ca còn lại chỉ kiểm quyết định định tuyến. Gồm ba ca lỗi schema mặc định, bốn quyết định ngoài lát (XP hai lần, roll, sell) và ba ca custom. Zod chuẩn hóa ở harness, nên kết quả chưa xác minh một lớp validation hoặc normalization MCP trong Rust. Dispatcher và descriptor của probe giữ nguyên. Node tiếp tục phục vụ evaluate thật. Chưa có router fallback production nối adapter này.

## Blocker đã tái lập

- `double-rounding`. Với cấp null, giá 1 và priority `0.0115`, điểm mua thô khoảng `0.0046`. Node định dạng trực tiếp thành `0.00`. Trace CLI trả `0.005` và prototype định dạng thành `0.01`.
- `roll-threshold`. Điểm roll thô `0.4501` làm Node thêm “Mua trước rồi mới roll”. Điểm report `0.45` khiến prototype bỏ câu này.

Cả hai ca chạy Node stdio mới và ghi nhận khác biệt có chủ đích. Chúng không được tính vào sáu ca khớp wire. Cần điểm thô hoặc dữ liệu định dạng tương đương từ decision-core cho bước tiếp theo. Phần tích hợp vẫn cần chứng minh validation và fallback production.

## Tái lập

Từ gốc checkout đã cài `npm ci`, dùng Node 24.22.3 và Rust 1.83.0. Workflow hiện có dựng decision-core đã ghim trong thư mục tạm trên mỗi OS. Chạy thủ công bằng Git Bash trên Windows hoặc Bash trên Linux.

```sh
pin=3c045524d7bc12ebdb6c66c7d7147f27ab11955e
git fetch --no-tags --depth=1 origin "$pin"
scratch=$(mktemp -d)
git archive "$pin" rust/decision-core | tar -x -C "$scratch"
cargo +1.83.0 build --locked --target-dir "$scratch/target" --manifest-path "$scratch/rust/decision-core/Cargo.toml"
binary="$scratch/target/debug/tft-decision-core"
if [[ "$(uname -s)" == MINGW* || "$(uname -s)" == MSYS* ]]; then binary=$(cygpath -m "$binary.exe"); fi
TFT_EVALUATE_TRACE_BIN="$binary" node --test rust/mcp-transport/tests/evaluate_oracle/adapter.test.mjs
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --lib --bins
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --test process_parity
```
