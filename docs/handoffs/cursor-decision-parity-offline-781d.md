# Bàn giao: khóa hợp đồng quyết định offline

- Nhánh: `cursor/decision-parity-offline-781d`
- Commit mã: `940feb38080c78cd08c3453425179d52607e4eb0`
- Commit gần nhất: commit bàn giao ngay sau `940feb38080c78cd08c3453425179d52607e4eb0`. Hash head ghi trong mô tả PR.
- Agent / người: Cursor cloud agent
- Ngày: 2026-12-03
- Trạng thái: xong mốc

## Mục tiêu

Khóa đầu ra offline của entry point Node trên master `013450a6d57ad766401660e6999fa92f99cceb42` để #17 port từng quyết định sang Rust theo parity. Không port runtime trong việc này.

## Đã xong

- Thêm `test/harness/decision-parity/`. Không sửa `src/`, schema production, `package.json`, `package-lock.json`.
- Oracle gọi đúng `tft_evaluate_state` (schema zod của tool, `rules` và `profile` null) và tiến trình `node src/main.js` với `TFT_SOURCE=replay`.
- Tách `check` khỏi `pin`. `check` và `npm test` chỉ so 11 ca, không gọi git. `pin` đối chiếu blob `013450a6` trên đúng dependency: `decide.js`, `reason.js`, `odds.js`, `profile.js`, `rules.js`, tool MCP, CLI, coach, app, log, `sources.js` và khóa phụ thuộc. Không quét cả `src/engine`, nên `unknownFields.test.js` không làm `pin` fail. `generate` vẫn từ chối khi `pin` lệch. File `expected/oracle.json` không đổi.
- Đọc `src/data/fixtures/replay-synthetic.json` (6 frame) và năm ca synthetic cực tiểu: dữ liệu đủ, trường optional/unknown, vàng thiếu dẫn đến hold, hình state sau khi HUD stale bị loại cũng hold, và hai ô shop cùng điểm thì ô sớm hơn thắng.
- `check` fail khi input hoặc expected bị đổi. Đã chứng minh bằng test, không sửa fixture đã commit.
- Đối chiếu Set 19 ở `64af37199ddce6e07b6d2dba0e2464a7d234e464` chỉ để ghi khác biệt. Không chép fixture từ nhánh đó.
- `docs/agents/claims.md` trên master không có claim hiệu lực cho đường dẫn này (dòng trong bảng là ví dụ). Không sửa bảng claim.

## Kết quả đo (nếu có)

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Oracle MCP + CLI | Node v22.23.5, mã `940feb38080c78cd08c3453425179d52607e4eb0`, base `013450a6d57ad766401660e6999fa92f99cceb42` | `node test/harness/decision-parity/run.mjs check` | 11 ca synthetic | khớp `expected/oracle.json`, thoát 0 | Không phải nhãn tay. Expected do chính entry point sinh ra rồi được khóa. |
| Test harness | cùng phiên bản | `node --test test/harness/decision-parity/parity.test.js` | 7 test | 7 pass | Gồm ca fixture bị đổi phải fail và expected bị đổi phải fail. |
| `npm test` | cùng phiên bản | `npm test` | 190 test | 190 pass, 0 fail, khoảng 2,1 s | 182 test cũ cộng 7 test mới và 1 lần nạp `run.mjs` không có assertion. |

Dữ liệu là synthetic, không đối chiếu với ván TFT thật.

## Đang chạy

Không có tiến trình nền.

## Chưa xong / bị chặn

- Chưa port Rust. Việc đó thuộc #17 sau khi oracle này được nhận.
- Chưa khóa hòa buy/xp/roll bằng một ca số, vì không chế ba điểm cho bằng nhau. Luật `>=` nằm trong `decide()` và được ghi trong README.
- Chưa gọi `usableHud`: cửa stale dùng `Date.now()`. Ca `stale-hud-rejection-shape` chỉ khóa state quyết định sau khi cửa đó loại HUD.
- Oracle Set 19 (`suggestion` / `invalidate` / `suggestionRefresh`, hành động `position`) là giao diện khác CLI/MCP master. Không khóa ở đây.
- `npm test` đếm thêm `run.mjs` như một file rỗng. Không đổi `package.json` để loại nó, vì file khóa phụ thuộc nằm ngoài phạm vi.

Không có việc bị chặn bởi người khác.

## Yêu cầu dữ liệu

- Yêu cầu tôi đã gửi: không.
- Yêu cầu gửi cho tôi đang chờ: không.
- Dữ liệu tôi đã giao: `test/harness/decision-parity/expected/oracle.json`, schema `tft.decision-parity.expected.v1`, commit `940feb38080c78cd08c3453425179d52607e4eb0`.

## Quyết định đã chốt

- Entry point khóa là MCP `tft_evaluate_state` và CLI `src/main.js` replay, không phải một hàm bọc mới.
- Xác minh lịch sử (`pin`) tách khỏi xác minh đầu ra (`check`). Stack Set 19 được chạy `check`; `pin` chỉ dùng khi cần chứng minh blob còn đúng commit pin. `npm test` không gọi `pin`.
- Chỉ bỏ `ts` và `latencyMs` trên JSONL, cùng token thời điểm và `ms=` trên stderr. `stateHash` được giữ.
- So sánh sau khi sắp khóa UTF-16, giữ thứ tự mảng, và làm tròn số hữu hạn tới 6 chữ số thập phân.
- Luật, profile, auto-line và trait overlay để mặc định tắt.
- Không đưa `xpGoldRequired` hay fixture Set 19 vào oracle.

## Rủi ro và giả định

- Expected phản ánh engine master hiện tại, không phải một đáp án được người duyệt tay.
- `candidates[].hit` là số thô đã làm tròn 6 chữ số để Rust khỏi phải in đúng binary64 của Node. `decision.hit` và `score` vẫn là số engine đã làm tròn 3 chữ số.
- Spawn CLI dùng `SIGINT` sau đủ một dòng mỗi frame. Đã chạy trên Linux. Hai frame kề nhau trùng `stateHash|action|slot` sẽ làm CLI nuốt dòng sau; các ca hiện tại không trùng.
- Khác biệt `hp` và `xpGoldRequired` của `decide()` trên `64af371` chưa thành oracle vì master không có hành vi đó và MCP master không nhận `xpGoldRequired`.

## Cách tiếp tục

1. `git rev-parse HEAD` và `git diff --stat 013450a6d57ad766401660e6999fa92f99cceb42 -- src package.json package-lock.json` phải rỗng trên phần engine.
2. `node test/harness/decision-parity/run.mjs check` trên mọi nhánh. `node test/harness/decision-parity/run.mjs pin` chỉ khi nhánh vẫn phải khớp blob pin.
3. Đọc `test/harness/decision-parity/README.md` trước khi port từng quyết định.
