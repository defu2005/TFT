# Bàn giao: lát cửa shop và HUD roll Set 19

- Nhánh: `cursor/set19-shop-hud-roll-8967`
- Commit mã: `b11b31877e974581b66bd15ee557ad76dc9e8add`
- Commit bàn giao trước lần chạy lại: `826cc658c20abe733665fac4616be80163145cab`
- Base được ghim: `4c987bdc100e23b2291bcdc305b5e1cf9a4cb9a3` (head PR #32, nhánh `cursor/set19-foundation-slice-ec9c`)
- `origin/master`: `013450a6d57ad766401660e6999fa92f99cceb42`
- Oracle, không nằm trong diff: `64af37199ddce6e07b6d2dba0e2464a7d234e464` trên `codex/set19-realtime-backlog`
- Agent: Cursor Grok
- Ngày: 2026-12-04
- Trạng thái: xong lát cửa shop / HUD roll. Draft, xếp trên #32. Chưa merge.

## Mục tiêu

Đưa lát 2 trong danh mục #23 lên đúng commit nền #32. Giữ hợp đồng schema VOD đã kiểm ở #32. Cửa shop, config roll, mô phỏng HUD và freshness TTL chạy trên Node. Guard Rust chỉ là đường tùy chọn sau khi bản thân nó chạy đúng. Không kéo lát XP, ngữ cảnh nhân quả, renderer, media, holdout hay nhánh native.

## Đã xong

- Đọc `docs/agents/` và `git show origin/master:docs/agents/claims.md`. Bảng claim chỉ còn dòng ví dụ. Phiếu #34 giao lát này, gồm script HUD và replay. Không sửa `src/engine/decide.js`, `package.json` hay file test của #23.
- Cherry-pick bảy commit mã từ oracle lên `4c987bdc`. Cây tại `04de87e4` trùng `64c50b7b` ngoài hai file sẵn có của #32 (`vodSchemaCompatibility.test.js` và bàn giao lát nền).
- `ff72d5cf` là merge. Phần giữ lại là cờ `--rust-shop-guard` mặc định tắt, đường OCR không cần detector, và test OCR-only. Không lấy nhánh Scarra.
- Thêm `src/replay/hudFreshnessTtl.test.js` để khóa tuổi gợi ý 250 ms trên đồng hồ media và trên đồng hồ tường.

## Chênh lệch với từng commit upstream

| Upstream | Nhánh này | Cây | Việc |
|---|---|---|---|
| `3c5c2aceb59f33aab5a9f3e4457f63eb29f198e9` | `65e6084c84c66ebdfbf70df5846963b689fcb7ea` | trùng, cộng hai file #32 | Config roll và bench đã quan sát |
| `ded9fbdecfdbbd9f3e24733d1cb5b7544c744d6e` | `54dccd9124cbe8490033bc0ed50ad756e4925acc` | cùng cách trên | Entry `scripts/replay-set19-hud.js`, HUD 19.1 |
| `151574dcb09073d945512b7166fad1c7329305f4` | `2df5feeb481bad991b1ec6942ed0332ae561b75b` | cùng cách trên | Guard Rust và `ShopVersionGate` |
| `dd82a0a35bd702d1e9b679188a964183ecc9d4a6` | `dcba66801563658d09a16e0732115105ea695171` | cùng cách trên | Một chữ trong bàn giao cũ |
| `0165beea406e591e86b5bea8cbcfefc5260ec842` | `571a822b21fdc84cce05bdc89d6e88607466b2cf` | cùng cách trên | Loại OCR shop cũ trả về sau lúc đổi |
| `735c9785e97cc57bd9947f200d3100af6b43bbe1` | `1fc131bf1236c0450ec2d0875e4735781ce7426d` | trùng sau khi xử lý xung đột tài liệu | Đồng hồ replay, lọc thẻ nhô |
| `64c50b7b336cedc0098f84899ed8b5a963c0cc8c` | `04de87e4f7aab12ada1037e3860479c3c00698e1` | trùng, cộng hai file #32 | Shop bị che khác shop đổi |
| `ff72d5cfce4b925d3884d42211d2fcc893e7ecda` | `6152334b03e416b9833a85bf4f23bc673265df8d` | đã điều chỉnh | Guard Rust thành cờ, không kéo Scarra |

`git diff 64c50b7b 04de87e4` chỉ còn hai file của #32. Ba blob schema trên head lát này vẫn là blob của #32:

- schema `2f4f7b13b1495b09d7bf1ca0935162f00e97b552`
- tài liệu `f27628a547d0ca1601eaa63125a1757f316c0b93`
- ví dụ `f412f947c80c6ac9c11a597fa18fd8a44ecddd1d`

`src/engine/decide.js` vẫn blob `77f54f9754dda286003cb09be0832de5ce6d8eec`.

## Khoản đã điều chỉnh

- Không lấy `606038cf` (một dòng đếm test Python). `735c9785` viết lại đúng đoạn đó. Cherry-pick xung đột ở `docs/handoffs/set19-shop-change-guard.md`; giữ đoạn của `735c9785`.
- Không lấy `fdc119dd` và `4c890e73`. Đó là kiểm định VOD Scarra, không nằm trong danh sách pin và không cần cho cửa shop. File không có trong diff: `docs/set19-independent-hud-validation.md`, `scripts/hud-campaign/scarra-2946515910-1080p.json`, `src/data/fixtures/set19-independent-scarra/input.json`.
- `ff72d5cf` có hai cha: `4c890e73` và `64c50b7b`. Câu trong `docs/set19-realtime-replay.md` trỏ tới file Scarra được đổi thành ghi chú hai commit bị loại. Phần `--rust-shop-guard`, đường OCR mặc định và test không detector giữ nguyên nội dung `ff72d5cf`.
- Không sửa `src/replay/set19OrderingRegression.test.js`. File đó thuộc #23.

## Hợp đồng giữ lại

Payload ví dụ không có `reroll_price` vẫn được replay nhận. Ngưỡng XP bỏ trống vẫn là 50 vàng. `item_inventory`, `augment_offer` và `event.details.augment_slot` vẫn chưa có trong schema, như bàn giao #32. Lát này không đọc các trường đó.

Config roll `src/data/fixtures/set19-live-roll/config.json` có `dataKind: vod`, một mục tiêu Ekko, lấy từ commit pin `3c5c2ace`. Nguồn mô tả trong `docs/set19-realtime-replay.md` là VOD công khai Un33d, patch 19.1. Không có ảnh hay video trong diff. Test Node dùng HUD tổng hợp dựng trong mã. Test Python tạo clip tạm bằng FFmpeg rồi xóa.

## Guard Rust

Mặc định tắt. `scripts/replay-set19-hud.js` chỉ spawn `scripts/detect-set19-shop.py` khi có `--rust-shop-guard`. Script đó cần binary release. `cargo test --locked` đạt 10 ca. `cargo build --release --locked` xong. Hai ca `test_set19_replay_sync` gọi binary đó với clip tổng hợp và đạt. Vì đường này chạy đúng, nó được giữ làm tùy chọn, không phải điều kiện của `npm test`.

## Kết quả đo

Node v22.23.5. Python 3.12.3. rustc 1.83.0. FFmpeg 6.1.1. Pillow 13.0.0 cài cục bộ để chạy unittest, không thêm dependency vào repo. `npm ci --ignore-scripts` thêm 95 gói. Không đổi hạn mức, không gọi dịch vụ trả phí. Chưa đối chiếu nhãn tay. Không có workflow CI trong repo.

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Bộ Node | `b11b31877e974581b66bd15ee557ad76dc9e8add` | `npm test` | 221 | 221 đạt, 0 lỗi, 0 bỏ qua, 2775 ms | #32 là 209. Phần thêm là HUD, version gate, playback và TTL |
| Bộ Node, chạy lại | `826cc658c20abe733665fac4616be80163145cab` | `npm test` | 221 | 221 đạt, 0 lỗi, 0 bỏ qua, 2807 ms | Commit đó chỉ thêm file bàn giao |
| Entry point replay | cùng SHA, trong bộ trên | `node --test src/replay/hudFreshnessTtl.test.js` | 1 ca gọi script không đối số | đạt | stderr có `--planning-clip` và `--rust-shop-guard` |
| TTL đồng hồ media | cùng SHA | cùng file, ca giữa | 1 HUD tổng hợp | đạt | `validUntilMediaMs` 5250 khi media 5000 và tuổi 250. Lag đúng 250 ms thì `state_expired_before_emit` |
| TTL đồng hồ tường | trước commit test, rồi nằm trong `npm test` | ca thứ ba của file trên, đo riêng 3 lần | 3 lần, tuổi 250 ms, mẫu trùng sau 120 ms | 244,7 ms; 247,4 ms; 247,2 ms. Cả hai gợi ý `validUntilMediaMs` 250 | Không kéo tới khoảng 370 ms. Chưa đối chiếu nhãn tay |
| Rust | mã guard tại `6152334b` | `cargo test --locked --manifest-path rust/shop-change/Cargo.toml` | 10 | 10 đạt, 0,01 s | Không cần video |
| Python shop/HUD | cùng mã, sau `cargo build --release --locked` | `PYTHONPATH=scripts python3 -m unittest -v test_set19_replay_sync test_set19_hud test_hud_ocr` | 23 | 18 đạt, 5 bỏ qua, 0 lỗi, 5,495 s | 5 ca ảnh Set 18 bỏ qua vì thiếu Tesseract và `TFT_SET18_ART_ZIP`. Hai ca sync dùng clip tổng hợp |
| Hồi quy thứ tự #23 | `b11b3187`, file chép tạm từ `8e429049` rồi xóa | `node --test --test-reporter=spec src/replay/set19OrderingRegression.test.js` | 5 | 0 đạt, 5 bỏ qua, 0 lỗi | File không nằm trong diff |

## Ca #23 còn thiếu dependency

Năm ca dùng chung một điều kiện trong file của #23. Trên nhánh này điều kiện chỉ còn thiếu một đường:

- Có: `scripts/replay-set19-hud.js` (`ded9fbde`)
- Có: `src/data/fixtures/set19-live-roll/config.json` (`3c5c2ace`)
- Có: `src/data/fixtures/set19-replay.demo.json` (lát 1, #32)
- Thiếu: `scripts/show-set19-suggestions.js` (`4954e9e3`, lát renderer)

Tên ca bỏ qua, đúng thông báo của file test:

1. refresh cùng PTS không kéo dài hạn gợi ý
2. OCR đang scout bị loại và mẫu trước lúc mở lại không sống lại
3. kết thúc luồng sạch loại OCR đang chờ rồi mới thu hồi thẻ cũ
4. freshness giữ identity snapshot và tách at của ảnh khỏi context
5. replayRealtime giữ nguyên snapshot tổng hợp và từ chối bản trùng

Bỏ `skip` ở bản chép tạm thì cả năm ca dừng trước assertion vì `loadReplay()` import `src/replay/runtimeObservation.js`, file chưa có (`f4a5e5e5`). Phần thân ca 5, gọi riêng `replayRealtime` với demo tổng hợp và không import file đó, đạt: snapshot không bị sửa và id trùng bị từ chối. Ca 5 vẫn bỏ qua trên file #23 vì điều kiện chung.

Phần việc các ca còn cần, ngoài file renderer và `runtimeObservation.js`:

| Ca | Còn thiếu so với lát này |
|---|---|
| 1 | `suggestionRefresh` tại `e8ffc387`. TTL terminal của renderer tại `6bb80d63`. Harness gửi `shopProgress` và `now`; `replayHud` lát này không nhận hai thứ đó |
| 2 | `autoContext`, `context_scouting`, `before_context_reopened` từ `4c90f6aa` đến `e8ffc387` |
| 3 | `ocrHeld` / `detector_behind` và `staleOcrDropped` lý do `stream_ended` trước `invalidate`. Lát này khi đóng luồng chỉ phát `invalidate` / `stream_ended`. Nửa sau ca còn cần renderer |
| 4 | `freshnessWaitMs` tại `487185c5`, rồi identity `observation.at` tách `context.at` tại `f4a5e5e5` |
| 5 | Thân ca đã chạy được với `replayRealtime` của #32. File test vẫn chờ hai dependency chung ở trên |

TTL 250 ms đo trong bảng trên là tuổi gợi ý của decider và `setTimeout` trong `replayHud`. Đó không phải TTL terminal 800 ms của ca 1.

## Đang chạy

Không có tiến trình nền.

## Chưa xong / bị chặn

- Lát 3 đến lát 5 trong danh mục #23 chưa vào nhánh này. Năm ca thứ tự chưa chạy thân trên file của #23.
- Bảng claim trên master không có dòng thật.
- Không merge, không force-push.

## Yêu cầu dữ liệu

- Không gửi request mới.
- Không đưa media, frame khóa, hay fixture Scarra. Clip Python chỉ tồn tại trong thư mục tạm của test.

## Quyết định đã chốt

- Dừng ở hành vi `ff72d5cf` của đường shop/HUD, sau khi bỏ nhánh Scarra.
- Giữ schema #32. Không thêm `item_inventory` hay augment.
- Giữ guard Rust vì 10 ca Rust và 2 ca video tổng hợp đạt, và vì lệnh replay mặc định không cần binary.
- Không đưa file test #23 vào diff.

## Rủi ro và giả định

- Hành vi khóa của lát này là hành vi shop/HUD tại `ff72d5cf` sau điều chỉnh, chưa phải tip `64af371`. Năm ca #23 được chứng minh trên tip đó.
- Số đo Un33d trong tài liệu upstream là một lượt trên clip không có trong git. Phiên này không chạy lại clip đó.
- Ba lần TTL tường nằm dưới 250 ms khoảng 3–6 ms. Biên test là 170–370 ms để không gãy vì trễ lịch, vẫn bắt lỗi kéo thêm một tuổi 250 ms.
- Không có validator JSON Schema đầy đủ. Không có CI trong repo.

## Thứ tự tích hợp

1. #32, base `013450a6`, head `4c987bdc`.
2. PR của nhánh này, base là nhánh #32, chỉ phần sau `4c987bdc`.
3. Ô trống, mua, freshness detector, XP và replay kết hợp: `f4ec013d`, `0a1220df`, `487185c5`, `d08505b0`, `6c63667c`, `dedf3ac4`, `844752c5`, `63da7189`, `14549df3`.
4. Ngữ cảnh nhân quả đến `e8ffc387`.
5. Observation và renderer: `f4a5e5e5`, `4954e9e3`, `6bb80d63`.
6. File test của #23.

## Cách tiếp tục

1. `git merge-base HEAD origin/master` ra `013450a6d57ad766401660e6999fa92f99cceb42`. Cha của `b11b31877e974581b66bd15ee557ad76dc9e8add` là `6152334b03e416b9833a85bf4f23bc673265df8d`.
2. `npm test`. Kỳ vọng 221 đạt, 0 lỗi.
3. `node --test src/replay/hudFreshnessTtl.test.js` cho TTL và entry point.
4. Đọc bàn giao #32 trước khi thêm trường vào ba đường dẫn schema.
