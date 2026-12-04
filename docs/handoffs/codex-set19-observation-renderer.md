# Bàn giao observation và renderer Set 19

- Mốc #47 trong kế hoạch #17. Nhánh `codex/set19-observation-renderer`, trạng thái xong lát.
- Base là head #52 trên `codex/set19-xp-freshness` tại `6f7927ea5be6866c601311c008e069d9da60f903`.
- Commit mã `d7b1664e1891dd7b98f98c5308ebd2d8c5310bbd`. Oracle dùng để đối chiếu là `64af37199ddce6e07b6d2dba0e2464a7d234e464`.

## Phạm vi

- Từ `f4a5e5e592310c2aa2826aec42e28228f55d0d70`, thêm schema `tft.runtime.observation.v1` và gắn observation vào bản ghi HUD. `at` của ảnh giữ PTS và time base gốc. `context.at` chỉ thời điểm detector quan sát context. Có phân biệt ô trống, ô chưa đọc được và giá hoặc tier chưa rõ.
- Từ `4954e9e37e58bca0dd2918f4043701bca781fcb5` và `6bb80d63478ba113ee8022af2e5766976254cb31`, thêm terminal renderer và test CLI. Renderer xử lý refresh, invalidate, nguồn JSONL kết thúc, thời hạn media và thời gian vận chuyển ở chế độ live. Các file chấm điểm và chạy thử capture thuộc phần hoãn.
- Để chạy đủ #23, dùng phần nhận context có sẵn trong bản ghi detector từ `4c90f6aae4c82eaa930403ac79f0e1732f43cef7` và phân biệt gợi ý mới với refresh từ `e8ffc387d1aa3147f2b150b916e2b5e504465439`. Context chỉ bật qua API `replayHud({ autoContext: true, ... })` với detector đồng bộ. Khi evidence đóng hoặc quá hạn, replay thu hồi thẻ và chặn OCR cũ. Phần tự phát hiện context từ pixel, CLI auto-context, scout positioning và capture nằm ở lát sau.
- Đưa nguyên file hồi quy từ head #23 `67f18f5371a5a6fcb9fbfa55c19b055c3d7e705a`, gồm sửa harness renderer `90414256d23d0518070483a3696ab4eeaa67f1b7`. SHA-256 của file là `2360f165dfc2e48f431e38161cfc383691671350fe982a58091c4fc3398d44e4`. Schema #32, fixture cũ và đường quyết định Node giữ nguyên.

## Chạy lại

Node v24.22.3 trên Linux. Chạy trong repo sau khi đã cài dependency.

| Lệnh | Kết quả trên commit mã |
| --- | --- |
| `npm ci --ignore-scripts --offline --cache /workspace/work/npm-cache` | 95 package |
| `npm test` | 256 đạt, 0 lỗi, 0 bỏ qua |
| `node --test --test-reporter=spec src/replay/shopVersion.test.js src/replay/hudFreshnessTtl.test.js src/replay/hudPlayback.test.js scripts/show-set19-suggestions.test.js src/replay/set19OrderingRegression.test.js` | 38 đạt, 0 lỗi, 0 bỏ qua |
| `git diff --check 6f7927ea HEAD` | Exit 0 |

Năm ca #23 gọi `replayHud`, `createHudRollDecider`, `runtimeObservation`, `replayRealtime` và tiến trình CLI renderer thật. Nguồn OCR/detector, hai lần đọc TTL và các bản ghi renderer đều là dữ liệu tổng hợp.

- HUD. Hai mẫu cùng PTS đến cách nhau 120 ms. `suggestion` và `suggestionRefresh` giữ cùng revision và `validUntilMediaMs = 250`. Invalidate ghi media time 250 ms. Phép đo riêng từ lúc phát thẻ đến lúc thu hồi là 242,3 ms theo đồng hồ tường.
- Renderer. Một thẻ có hạn media 800 ms. Gửi refresh cùng hạn sau khoảng 400 ms. CLI vẽ đúng một lần và báo hết hạn sau 800,9 ms theo đồng hồ tường.
- Ca scout, kết thúc luồng, identity snapshot và việc từ chối snapshot trùng đều đạt. Cả năm ca #23 đã chạy, còn 0 ca chặn. Quan sát `source: "screen"` chỉ được kiểm bằng dữ liệu tổng hợp. Lát này chưa xác minh luồng capture hoặc context từ pixel.
