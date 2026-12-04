# Hợp đồng quyết định offline

Oracle này khóa đầu ra của entry point Node đang có trên master `013450a6d57ad766401660e6999fa92f99cceb42`. Rust sau này đối chiếu từng quyết định với các file ở đây. Harness không port runtime và không sửa engine.

## Lệnh

Từ gốc repo:

```bash
node test/harness/decision-parity/run.mjs check
node test/harness/decision-parity/run.mjs pin
node test/harness/decision-parity/run.mjs generate
node --test test/harness/decision-parity/parity.test.js
```

`check` chỉ so 11 ca với entry point đang chạy. Không gọi git. Đây là lệnh mà `npm test` chạy, kể cả khi stack Set 19 đã sửa `decide.js` có chủ ý: lệch đầu ra thì fail, còn file test mới dưới `src/engine/` thì không.

`pin` chạy cả 11 ca từ cây Git của commit `013450a6d57ad766401660e6999fa92f99cceb42` được trích vào thư mục tạm bằng `git archive`. Toàn bộ mã, dependency nội bộ và fixture lấy từ SHA đó. Harness, manifest ca và expected lấy từ nhánh đang kiểm tra. Dependency npm được cài trong cây tạm theo lockfile lịch sử với `npm ci --offline --ignore-scripts`. Kết quả hiển thị SHA cùng số ca hoặc diff oracle. Thư mục tạm được dọn sau khi chạy.

Cần Git, tar, Node, npm, đủ Git objects ở máy và npm cache đã chứa dependency của lockfile lịch sử. Có thể chuẩn bị cache bằng `npm ci --ignore-scripts` trong checkout của SHA đó. Nếu thiếu commit hay object, lấy đúng SHA và objects về trước. Nếu thiếu cache, npm báo package cần nạp. Cả hai trường hợp đều thoát lỗi. `pin` đọc riêng cây lịch sử nên có thể chạy từ stack Set 19 và nằm ngoài `npm test`.

`generate` dùng cùng cây lịch sử và chỉ ghi `expected/oracle.json` ở nhánh hiện tại khi chạy thành công. Chỉ dùng lệnh này khi chủ động tái sinh expected. `npm test` nạp `run.mjs` như một file không có assertion; file này không chạy lệnh khi bị nạp.

## Entry point được gọi

Không có hàm quyết định mới.

- **MCP offline:** `registerTools` rồi gọi handler `tft_evaluate_state` sau khi parse đúng `inputSchema` mà tool đã đăng ký. `rules` và `profile` đều `null`, cùng mặc định của `src/mcp/server.js` khi không đặt `TFT_RULES` và `TFT_PROFILE_FILE`. Phần khóa là JSON trong `content[0].text`. Khung JSON-RPC của stdio không nằm trong oracle.
- **CLI:** tiến trình `node src/main.js` với `TFT_SOURCE=replay`, `TFT_INTERVAL_MS=40`, và một fixture replay dựng từ đúng các frame đã đưa vào MCP. Oracle giữ bản ghi JSONL. Dòng stderr được parse và phải khớp bản ghi đó trong cùng lần chạy.

`decide()` chỉ chạy bên trong hai entry point này.

## Trường thời gian và metadata bị bỏ

Chỉ những trường sau bị bỏ khỏi bản ghi CLI trước khi so:

| Nơi | Bỏ | Giữ |
|---|---|---|
| JSONL | `ts`, `latencyMs` | `schema`, `source`, `sourceKind`, `stateHash`, `known`, `state`, `decision`, `reason` |
| Dòng stderr | token thời điểm ISO ở đầu dòng, token `ms=<số>` | `level`, `gold`, `hp`, `stage`, `action`, `slot` nếu `slot >= 0`, `score`, phần còn lại là `reason.text` |
| MCP | không có trường thời gian trong thân tool | toàn bộ object `explain` |

Dòng khởi động `TFT coach (replay) ghi log vào ...` không thuộc oracle. Đường dẫn log là file tạm.

`stateHash` được giữ. Nó là hàm của state, không phải của đồng hồ.

## Dạng so sánh

Sau khi bỏ trường ở trên, hai bên được đưa về JSON rồi mới so:

- khóa object sắp theo thứ tự UTF-16 (`Array.prototype.sort` mặc định);
- thứ tự mảng giữ nguyên, vì thứ tự `candidates` là một phần hợp đồng;
- số hữu hạn làm tròn 6 chữ số thập phân bằng `Math.round(n * 1e6) / 1e6` (phần `.5` đi về phía +∞).

Engine đã tự làm tròn `score` và `decision.hit` tới 3 chữ số. `candidates[].hit` vẫn là số thô của `hitChance` trước bước này. Bước 6 chữ số chỉ để Rust không phải tái hiện đúng chuỗi `JSON.stringify` của số thực Node. Không xóa trường nào khác.

## Giao diện MCP `tft_evaluate_state`

Input, đúng khóa mà schema master đăng ký:

- state: `level`, `gold`, `hp`, `stage`, `shop`, `target`, `board`, `freeRolls`, `hudGoldUnknown`, `hudLevelUnknown`, `shopUnknownSlots`, `bench`
- unit trong shop: `id`, `cost`, `copiesOwned`, `priority`, `poolCopies`, `champsAtCost`, `takenByOthers`, `price`
- target: `id`, `cost`, `copiesLeft`, `priority`, `champsAtCost`
- unit trên board/bench: `id`, `star`, `priority`, `sellValue`

`shop` là mảng đúng 5 phần tử, hoặc `null`, hoặc vắng. Schema từ chối độ dài khác. `level` và `gold` được `null` (không biết). `xpGoldRequired` không có trong schema; khóa lạ bị zod bỏ trước khi vào `decide()`.

Output là object `explain`:

- `action`: `hold`, `buy`, `xp`, `roll`, `sell`
- `text`: câu tiếng Việt, gồm caveat tỉ lệ shop
- `factors`: `hpUrgent`, `gold`, `level`, `stage`, `shopKnown`, `targetSet`
- `caveats`: mảng chuỗi
- `candidates`: đúng thứ tự trace của `decide()`: ô shop 0..4, rồi `xp`, `roll`, rồi `sell` nếu có

`action` không kèm `slot` riêng. Ô được mua nằm trong `text` (`Mua ô N`, N đếm từ 1) và trong candidate có `slot`.

## Giao diện CLI

Input là fixture replay `{ "synthetic": true, "frames": [ state, ... ] }`. Frame đi thẳng vào coach, không qua zod.

Bản ghi JSONL có `schema` 2, `source` `"engine"`, `sourceKind` `"replay"`, `decision` `{ action, slot, bench, score, hit }`. `bench` của một lệnh bán chỉ có ở đây. Dòng stderr không in `bench`.

Coach gắn thêm phần CLI mà tool MCP không gắn:

- `gold == null` hoặc `level == null` đặt `hudGoldUnknown` / `hudLevelUnknown` trên state đã ghi;
- `reason.factors` thêm `oddsObserved` và `oddsMismatch` (cả hai `null` khi frame không có hàng odds);
- caveat và đoạn nối vào `text` khi vàng/cấp không biết hoặc có `shopUnknownSlots`.

Vì vậy `reason.text` của CLI có thể dài hơn `text` của MCP trên cùng một input. Oracle giữ cả hai, không gộp.

`copiesOwned` bỏ trống trên frame replay vẫn bỏ trống trong `state` đã ghi và được `decide()` đọc như 0. Cùng input qua MCP thì zod điền mặc định 0 trước `decide()`. Kết quả hành động khớp; hình state đã ghi thì không.

`stateHash` không phân biệt `board`/`bench` vắng mặt với mảng rỗng. `freeRolls` vắng mặt và `freeRolls: 0` thì khác hash.

## Ca

`src/data/fixtures/replay-synthetic.json` là fixture synthetic sẵn có. `check` đọc file từ nhánh hiện tại. `pin` đọc fixture từ SHA lịch sử. Sửa frame làm thay đổi hợp đồng sẽ làm `check` fail. Sáu frame được giữ nguyên thứ tự, id `replay-synthetic#0` … `#5`.

Năm ca cực tiểu trong `cases/manifest.json`, cũng synthetic, tên tướng tự đặt:

| Id | Việc cần khóa |
|---|---|
| `sufficient` | Đủ board, bench, `freeRolls`, `poolCopies`. Kết quả `buy` ô 1 (index 1). |
| `optional-unknown` | Bỏ board/bench/freeRolls/target/`copiesOwned`. `level: null`, `shopUnknownSlots: [1]`, một `price: null`. Vẫn `buy` ô đã đọc; `hit` null; ô chưa đọc và ô mất giá không được mua. |
| `missing-gold-declines` | Có tướng và target, `gold: null`. Hành động `hold`. |
| `stale-hud-rejection-shape` | Hình state sau khi HUD bị bỏ: `gold` null, `level` null, `shop` null. Hành động `hold`. |
| `tie-slot-order` | Hai ô giống hệt nhau. Điểm buy bằng nhau, ô 0 thắng, `candidates` không sắp theo điểm. |

`usableHud` trong `standaloneSource.js` loại HUD khi tuổi ngoài `[0, 2000]` ms, `source !== "window"`, `hudDetected !== true`, sai schema hoặc sai set. Cửa đó dùng `Date.now()` nên không gọi trong oracle. Ca `stale-hud-rejection-shape` chỉ khóa state quyết định sau khi cửa đó đã loại bản ghi.

Thứ tự hòa mà `decide()` trên master bảo đảm và ca tie khóa lại:

- cùng một hành động buy, `score > bestBuy` nên ô sớm hơn giữ ghế khi điểm bằng nhau;
- `candidates` theo thứ tự xét, không theo điểm.

Hòa giữa buy/xp/roll (`buy` thắng khi `>=`, rồi `xp` thắng `roll` khi `>=`) có trong code nhưng không có ca số vì harness không chế điểm cho bằng nhau. Bán hòa theo `sellValue` cao hơn; giá bán bằng nhau thì ô bench sớm hơn được giữ. Chưa có ca bán.

## Oracle Set 19 không đưa vào fixture

Đối chiếu `64af37199ddce6e07b6d2dba0e2464a7d234e464` (`codex/set19-realtime-backlog`) với base này, chỉ đọc. Không chép fixture từ commit đó.

- `src/mcp/tools.js`, `src/main.js`, `src/engine/reason.js`, `src/core/coach.js` giống base. Hình CLI stderr và hình JSON của `tft_evaluate_state` không đổi ở commit đó.
- `src/engine/decide.js` khác ở ba điểm hành vi: đọc `state.xpGoldRequired` (`undefined` là ngưỡng cũ, `null` là chưa biết ngân sách XP, note `chưa xác minh ngân sách lên cấp`); không ép `hp` bằng `| 0`; `urgent` chỉ khi `hp` là số nguyên trong `0..30`. Trên master, `hp` null hoặc không nguyên thành 0 và được coi là urgent. MCP master vẫn từ chối `hp` không phải số, nên khác biệt này chỉ lộ trên đường replay/CLI nếu frame mang `hp` không nguyên hoặc `xpGoldRequired`.
- Oracle gợi ý Set 19 là luồng khác: `scripts/replay-set19-realtime.js` in JSONL `suggestion` / `invalidate` / `suggestionRefresh`, và `scripts/show-set19-suggestions.js` dựng thẻ `buy` / `roll` / `xp` / `position` kèm frame, PTS, evidence. Không phải dòng stderr của `src/main.js` và không phải object `explain`. Harness này không khóa hình đó.

## Giới hạn

- Luật U9 (`TFT_RULES`), profile (`TFT_PROFILE_FILE`), auto-line và trait overlay không nằm trong oracle. Mặc định là tắt.
- Không khóa `tft_hit_chance`, `tft_interest`, `tft_status`, log vòng lặp live, Live Client, hay đồng hồ HUD.
- Không đổi `src/`, schema production, `package.json`, `package-lock.json` trong PR oracle này.
- Đã chạy trên Linux với Node của máy này. Lệnh spawn gửi `SIGINT` sau đủ một dòng quyết định mỗi frame. `pin` cần `git` chạy được; `check` thì không.
