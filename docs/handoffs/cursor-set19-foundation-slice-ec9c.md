# Bàn giao: lát nền schema VOD và replay kinh tế Set 19

- Nhánh: `cursor/set19-foundation-slice-ec9c`
- Commit mã: `be7e0749509170a2f6e509e3329f09e1536ca81d`
- Commit bàn giao trước lần chạy lại: `f7baf714e21133b593098f501561419ae86f5c76`
- Base: `013450a6d57ad766401660e6999fa92f99cceb42` (`origin/master`)
- Oracle, không nằm trong diff: `64af37199ddce6e07b6d2dba0e2464a7d234e464` trên `codex/set19-realtime-backlog`
- Danh mục lát 1 do #23: `f864c5a0` đến `079d5db2`
- Agent: Cursor Grok
- Ngày: 2026-12-03
- Trạng thái: xong mốc lát nền. Chưa merge. Các lát sau chưa vào nhánh này.

## Mục tiêu

Đưa vào master đúng schema VOD, fixture và thay đổi engine/replay kinh tế của lát 1. Giữ payload cũ hợp lệ. Ghi trường oracle thuộc lát sau. Không nhập media, lát sau, nhánh native hay VOD benchmark.

Ba đường dẫn giao với hàng đợi compute, theo comment #17, thuộc lát này. Phiếu #29 nói queue cutout không sửa chúng:

- `docs/vod-input-schema.md`
- `schemas/tft.vod.input.v1.schema.json`
- `src/data/fixtures/vod-input-v1.example.json`

## Đã xong

- Cherry-pick chín commit lát 1 lên `013450a6`. Cây của từng commit mới trùng cây upstream tương ứng (`git diff` rỗng). Khác SHA vì cherry-pick.
- Thêm `src/replay/vodSchemaCompatibility.test.js` để khóa payload ví dụ không có `reroll_price` và trạng thái engine không có `xpGoldRequired`.
- Không sửa `docs/agents/claims.md`. Bảng trên master chỉ còn dòng ví dụ. Phiếu này yêu cầu đưa thay đổi `src/engine/decide.js`.

## Chênh lệch với từng commit upstream

Nội dung file giống hệt. Cột nhánh này là SHA mới.

| Upstream | Nhánh này | Cây | Việc |
|---|---|---|---|
| `f864c5a0903d212336d201b9140c01284a20e0b1` | `cc566b7d7c7229f9cd250d4a7af55a474a0dd358` | trùng | Schema VOD, tài liệu, ví dụ |
| `a921abff36908be1228fc4da7645a2377f906bd6` | `9d7fca0664d120e8c839ea2bebef645a2e714325` | trùng | Replay kinh tế 1× và demo tổng hợp |
| `3c76e1780557f2b1100f0e14dede6565cf3eabd7` | `107d8b416f40516784a20de226b040dfc79a944a` | trùng | Biên quan sát |
| `602ed86279be8f3e01cc7f8b9ced0ca7021f6f61` | `b7d66593b2641f552c4a23778531f5dab55a4bbc` | trùng | HP không đọc được không kích roll khẩn |
| `59e8aeededf1509a87e28bb02ae8c2925eaceb8e` | `8cc66defbca954083e3b7efb892fa583005df334` | trùng | Ghi chứng cứ phát hành trong bàn giao cũ |
| `56adc815ca8fd80515997ce51bb453354d751470` | `44792ae77a13318477ecd2c2ffc695df9bf032d5` | trùng | Mua khi roster còn quân chưa rõ danh tính |
| `c9dc6fc4a25cd7753de9a248b991710fd92af8a0` | `fb0ea9322440db10bd4e2e154773dc10bbd364f1` | trùng | Thu hồi gợi ý XP còn hiệu lực |
| `96126c4c084287845d49f375a960a0ab07d5a292` | `cf147221149ee15487153a78f25e867bce4705fd` | trùng | Ngân sách lên cấp; sửa `decide.js` và `rules.js` |
| `079d5db2063c58c7186ee93b6d7544072b2682bc` | `0fc4914e3e8786ccc3a9d290ec5fad1650cee1cb` | trùng | Đối chiếu giao dịch trả phí và miễn phí; `reroll_price` tùy chọn |

Commit riêng của nhánh này, không có upstream: `be7e0749509170a2f6e509e3329f09e1536ca81d`.

Blob ba đường dẫn trên HEAD lát 1 (`0fc4914e`), trước commit test:

- schema `2f4f7b13b1495b09d7bf1ca0935162f00e97b552`
- tài liệu `f27628a547d0ca1601eaa63125a1757f316c0b93`
- ví dụ `f412f947c80c6ac9c11a597fa18fd8a44ecddd1d`

`codex/compute-queue` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c` dùng schema `117535a72281fa6a643c2ac1eb3cdcb9eae7ab0f`, đúng blob của `f864c5a0`. Ví dụ cùng blob `f412f947`. Tài liệu cùng blob `f3a00d62` với `f864c5a0`. Phần thêm của lát này so với hàng đợi là một dòng `reroll_price` không bắt buộc và một đoạn mô tả trong tài liệu.

## Trường hoãn sang lát sau

Đối chiếu schema `079d5db2` với oracle `64af371`. Replay lát này không đọc các trường này. `additionalProperties: false` trên `state.self` và `event.details` nên payload oracle có chúng không khớp hợp đồng lát này. Payload cũ thiếu chúng vẫn khớp.

| Trường | Commit oracle | Lý do hoãn |
|---|---|---|
| `$defs.item_inventory` và `state.self.item_inventory` | `726c7422` | Khay đồ, ngoài kinh tế lát 1 |
| `state.self.augment_offer` | `5ceef0eb` | Bảng chọn lõi |
| `event.details.augment_slot` | `5ceef0eb` | Ô lõi trên sự kiện |

Không kéo commit sau `079d5db2`. Cửa shop và HUD roll bắt đầu ở `3c5c2ace`. Guard Rust nằm ở `151574dc` và `ff72d5cf`. Đo X11, scout, ranker, augment, trang bị và benchmark VOD nằm ngoài lát này.

## Payload cũ

- Ví dụ `vod-input-v1.example.json` không có `reroll_price`. Replay nhận file và trả `abstain` / `patch_unconfirmed` vì set và patch của ví dụ là `untested`. Không ném lỗi.
- `reroll_price` không nằm trong `required`. Payload synthetic thiếu trường này vẫn roll với giá 2, như test sẵn có.
- `xpGoldRequired` bỏ trống giữ ngưỡng 50 vàng. `decide.test.js` vẫn khớp ghi chú `cần 50`. `null` nghĩa là ngân sách lên cấp chưa biết.
- HP không phải số nguyên không còn bị coi là 0. Đó là sửa của `602ed862`. Ca HP số, gồm `hp: 30`, giữ roll khẩn.

## Kết quả đo

Node v22.23.5. `npm ci --ignore-scripts` thêm 95 gói. Không đổi hạn mức, không gọi dịch vụ trả phí. Chưa đối chiếu nhãn tay. Fixture tổng hợp và fixture chú thích VOD đã có trong lát 1. Không có ảnh hay video.

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Bộ Node | `be7e0749509170a2f6e509e3329f09e1536ca81d` | `npm test` | 209 | 209 đạt, 0 lỗi, 0 bỏ qua, 1231 ms | Master trước lát này là 182. Lát 1 upstream báo 207. Hai ca mới là payload cũ |
| Bộ Node, chạy lại | `f7baf714e21133b593098f501561419ae86f5c76` | `npm test` | 209 | 209 đạt, 0 lỗi, 0 bỏ qua, 1208 ms | Commit đó chỉ thêm file bàn giao |
| Tương thích payload cũ | cùng SHA | `node --test --test-reporter=spec src/replay/vodSchemaCompatibility.test.js` | 2 | 2 đạt, 56 ms | Ví dụ v1 và ngưỡng XP 50 |
| Bench quyết định | cùng SHA | `npm run bench` | 200000 quyết định mô phỏng | mua, 14.95 ms, 75 ns/quyết định | Không phải độ chính xác chiến thuật |
| Hồi quy thứ tự #23 | cùng SHA, file test chép tạm từ `8e429049` rồi xóa | `node --test --test-reporter=spec src/replay/set19OrderingRegression.test.js` | 5 | 0 đạt, 5 bỏ qua, 0 lỗi | File không nằm trong diff |

Năm ca #23 còn bỏ qua vì lát sau chưa có. Cả năm dùng chung một điều kiện. `src/data/fixtures/set19-replay.demo.json` đã có. Vẫn thiếu:

- `scripts/replay-set19-hud.js`, thêm ở `ded9fbde` (lát cửa shop / HUD)
- `src/data/fixtures/set19-live-roll/config.json`, thêm ở `3c5c2ace`. Nhánh này chỉ có `input.json` của fixture đó
- `scripts/show-set19-suggestions.js`, thêm ở `4954e9e3` (lát renderer)

Tên ca bỏ qua:

1. refresh cùng PTS không kéo dài hạn gợi ý
2. OCR đang scout bị loại và mẫu trước lúc mở lại không sống lại
3. kết thúc luồng sạch loại OCR đang chờ rồi mới thu hồi thẻ cũ
4. freshness giữ identity snapshot và tách at của ảnh khỏi context
5. replayRealtime giữ nguyên snapshot tổng hợp và từ chối bản trùng

Ca thứ năm gọi `replayRealtime` và demo đã có, nhưng điều kiện bỏ qua là chung nên chưa chạy thân ca.

## Đang chạy

Không có tiến trình nền.

## Chưa xong / bị chặn

- Lát 2 đến lát 5 trong danh mục #23 chưa được tích hợp. Năm ca thứ tự chưa chạy thật.
- Hàng đợi compute (#29) sẽ không sửa ba đường dẫn schema. Khi ghép, payload hàng đợi thiếu `reroll_price` vẫn hợp lệ với schema này. Payload có `item_inventory` chưa hợp lệ.
- Bảng claim không có dòng engine. `src/engine/decide.js` là vùng nóng và đã được sửa theo phiếu.

## Yêu cầu dữ liệu

- Không gửi request mới.
- Fixture JSON của lát 1 đi cùng diff. Media, frame khóa và đường `/workspace/scratch/` được bàn giao cũ nhắc tới vẫn ngoài Git.

## Quyết định đã chốt

- Dừng đúng `079d5db2`. Không lấy trường oracle thêm sau mốc đó.
- Giữ fixture chú thích `data_kind: vod` vì test kinh tế của lát đọc chúng. Không đưa file media.
- Không thêm validator JSON Schema và không thêm dependency. Hồi quy hẹp chỉ đọc schema và chạy entry point có sẵn.
- Không đưa file test #23 vào diff. File đó thuộc lát sau, khi đủ entry point.

## Rủi ro và giả định

- Hành vi khóa là hành vi ở `079d5db2`, chưa phải tip oracle. Năm ca thứ tự được #23 chứng minh trên `64af371`, không trên lát này.
- Fixture VOD là nhãn thủ công trên VOD công khai. Chưa đối chiếu lại nhãn trong phiên này.
- Không có bộ kiểm JSON Schema đầy đủ. Test mới kiểm trường có mặt, trường bắt buộc và việc replay nhận ví dụ.

## Cách tiếp tục

1. `git rev-parse HEAD` và `git merge-base HEAD origin/master` phải ra `013450a6d57ad766401660e6999fa92f99cceb42`.
2. `npm test`. Kỳ vọng 209 đạt, 0 lỗi.
3. Đọc `src/replay/vodSchemaCompatibility.test.js` trước khi thêm `item_inventory` hoặc `augment_offer` vào ba đường dẫn schema.
