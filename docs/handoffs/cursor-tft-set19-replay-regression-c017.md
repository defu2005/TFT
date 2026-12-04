# Bàn giao: khóa thứ tự replay Set 19

- Nhánh: `cursor/tft-set19-replay-regression-c017`
- Commit test: `eff092d8a81c60511b30b20318c851ad5e9eeede`
- Commit harness renderer: `90414256d23d0518070483a3696ab4eeaa67f1b7`
- Nhánh được gợi ý trong phiếu: `codex/tft-set19-replay-regression` (phiên này phải dùng tiền tố `cursor/` và hậu tố `-c017`)
- Base: `013450a6d57ad766401660e6999fa92f99cceb42` (`origin/master` lúc giao, kế hoạch #17)
- Đối chứng chưa merge: `64af37199ddce6e07b6d2dba0e2464a7d234e464` trên `codex/set19-realtime-backlog`
- Agent: Cursor Grok
- Ngày: 2026-12-04
- Trạng thái: xong mốc test. Chưa sửa hành vi. Chưa merge.

## Mục tiêu

Khóa các lỗ thứ tự mà #13 còn để ngỏ, bằng fixture tổng hợp gọi entry point thật của replay và renderer. Lập thứ tự slice cần đưa từ đối chứng vào master. Không mang diff của `64af371` vào nhánh này.

## Đã xong

- Đọc `docs/agents/` và claim trên `origin/master`. Bảng claim chỉ còn dòng ví dụ, không có claim thật. Phiếu nói PO giao file riêng nhưng không liệt kê tên file trong #17, #13 hay `claims.md`. Nhánh này chỉ thêm test và bàn giao, không sửa vùng nóng.
- Đọc audit #13 tại cùng SHA đối chứng. Năm ca mới phủ đúng phần audit ghi là chưa có test trọn: refresh cùng PTS, OCR đang scout và vừa mở lại, kết thúc sạch khi còn OCR chờ cùng thẻ cũ, freshness và identity snapshot.
- `src/replay/set19OrderingRegression.test.js` gọi `replayHud`, `createHudRollDecider`, `runtimeObservation`, `replayRealtime` và `scripts/show-set19-suggestions.js`.
- Trên đối chứng, 5 ca đều đạt, hai lần. Không thấy lệch với hợp đồng #13, nên không sửa mã replay hay renderer.
- Trên nhánh này 5 ca bị bỏ qua vì thiếu entry point. `npm test` giữ 182 ca cũ.
- Review renderer: không đổi fixture, mã replay hay ngưỡng kỳ vọng. `spawnSync` báo `error.code` khi không tạo được tiến trình. `setInterval` chờ thẻ được gỡ trên mọi đường thoát. Nếu không có thẻ và tiến trình không thoát, chờ dừng sau 1000 ms.

## Kết quả đo

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Hồi quy thứ tự | `64af37199ddce6e07b6d2dba0e2464a7d234e464` cộng file test, worktree `/tmp/set19-ref` | `node --test --test-reporter=spec src/replay/set19OrderingRegression.test.js` | 5 fixture tổng hợp, không media | 5 đạt, 0 lỗi. Lần hai cũng 5 đạt. Node v22.23.5 | Chưa đối chiếu nhãn tay |
| Hợp đồng cũ cộng hồi quy | cùng SHA | `node --test --test-reporter=spec src/replay/shopVersion.test.js scripts/show-set19-suggestions.test.js src/replay/hudPlayback.test.js src/replay/set19OrderingRegression.test.js` | 48 | 48 đạt, 0 lỗi, 2080 ms | 43 ca cũ vẫn đạt |
| Bộ Node của nhánh này | base `013450a6` cộng test mới | `npm ci --ignore-scripts` rồi `npm test` | 187 | 182 đạt, 5 bỏ qua, 0 lỗi, 1209 ms | Bỏ qua vì thiếu file đối chứng, không phải vì ca sai |
| Hồi quy sau khi sửa harness | `64af37199ddce6e07b6d2dba0e2464a7d234e464` cộng `90414256`, worktree `/tmp/set19-ref`, Node v22.23.5 | `node --test --test-reporter=spec src/replay/set19OrderingRegression.test.js` | 5 | 5 đạt, 0 lỗi, 1011,8 ms | refresh 891,5 ms; scout 2,9 ms; stream end 44,5 ms; freshness 2,3 ms; replayRealtime 4,8 ms |
| Skip trên nhánh này sau harness | head nhánh, chưa có entry point | `node --test --test-reporter=spec src/replay/set19OrderingRegression.test.js` | 5 | 0 đạt, 5 bỏ qua, 0 lỗi, 54,4 ms | Cùng lý do thiếu bốn file đối chứng |

Fixture đã chạy, tất cả tổng hợp:

- Mẫu HUD dựng trong test, đồng hồ điều khiển, không ảnh.
- `src/data/fixtures/set19-live-roll/config.json` trên đối chứng, chỉ để `createHudRollDecider` có một mục tiêu roll.
- `src/data/fixtures/set19-replay.demo.json` trên đối chứng, `data_kind: synthetic`, cho `replayRealtime`.

Không đổi hành vi. `validUntilMediaMs` của refresh cùng PTS giữ 250. Terminal với hạn media 800 ms, refresh cùng hạn sau 400 ms, thẻ hết hạn khoảng 848 ms, không bị kéo tới khoảng 1100 ms. OCR trong lúc scout rơi `context_scouting`; mẫu PTS trước lúc mở lại rơi `before_context_reopened`; mẫu đúng PTS mở lại được giữ và không tái phát thẻ cũ. Vàng đổi sau đó mới phát snapshot `hud-3`. Kết thúc sạch: `staleOcrDropped/stream_ended` rồi `invalidate/stream_ended`, invalidate không có `stateRevision`, renderer vẫn gỡ thẻ. Ảnh frame 0 chờ detector giữ `freshnessWaitMs` 12 và `snapshotId` `hud-0`; `observation.at` là frame 0, `context.at` là frame 1. `replayRealtime` không sửa mảng snapshot và từ chối id trùng.

## Đang chạy

Không có tiến trình nền.

## Chưa xong / bị chặn

- Năm ca chưa chạy được trên chính nhánh này. Chúng tự chạy khi bốn đường dẫn sau có mặt: `scripts/replay-set19-hud.js`, `scripts/show-set19-suggestions.js`, `src/data/fixtures/set19-live-roll/config.json`, `src/data/fixtures/set19-replay.demo.json`.
- Chưa đưa slice đối chứng vào master. PO duyệt thứ tự. Không merge, không force-push.

## Yêu cầu dữ liệu

- Không gửi request mới trong `docs/agents/requests/`.
- Claim trên `origin/master` không có dòng thật.
- Dữ liệu giao cho người sau là file test và danh sách slice dưới đây. Fixture tổng hợp nằm trên đối chứng, không copy vào diff này.

## Quyết định đã chốt

- Giữ diff tách khỏi `codex/set19-realtime-backlog`. SHA `64af37199ddce6e07b6d2dba0e2464a7d234e464` là oracle, không phải base của nhánh.
- Không sửa mã khi test đối chứng đã khớp hợp đồng #13.
- Khi thiếu entry point, test bỏ qua với lý do ghi ở skip và trong commit. Đây không phải bỏ qua một ca đang thất bại. Khi file xuất hiện, cùng năm ca chạy thật.

## Rủi ro và giả định

- Hành vi khóa là hành vi ở tip `64af371`, không phải ở từng commit giữa đường. Một slice sớm có thể chưa qua năm ca này.
- `src/engine/decide.js` bị slice đầu sửa. Đó là vùng nóng. Nhánh này không đụng file đó.
- Chưa chạy lại media khóa, Rust, Python, FFmpeg, X11, Windows, Lab RAM. Không có bộ kiểm JSON Schema; identity được so từng trường.
- Đồng hồ terminal của ca refresh là đồng hồ thật, khoảng 0,85 s. Hai lần chạy đều trong ngưỡng 700–980 ms.

## Slice đưa vào master, theo thứ tự

Chỉ để PO tích hợp. Không nằm trong diff của nhánh này. Mỗi slice lấy từ `codex/set19-realtime-backlog`, gốc chung là `013450a6`.

1. Schema và replay kinh tế: `f864c5a0` đến `079d5db2`. Có sửa `src/engine/decide.js` tại `602ed862` và `96126c4c`. Cần claim engine trước khi sửa vùng nóng. Fixture demo tổng hợp bắt đầu ở đây.
2. Cửa shop và HUD roll: `3c5c2ace`, `ded9fbde`, `151574dc`, `dd82a0a3`, `0165beea`, `735c9785`, `64c50b7b`, `ff72d5cf`. Guard Rust là tùy chọn. Năm ca này đạt mà không cần `cargo`. Các commit chỉ tài liệu xen kẽ (`606038cf`, `fdc119dd`, `4c890e73`) không đổi hợp đồng.
3. Ô trống, mua, freshness, XP và replay kết hợp: `f4ec013d`, `0a1220df`, `487185c5`, `d08505b0`, `6c63667c`, `dedf3ac4`, `844752c5`, `63da7189`, `14549df3`. Không tách riêng hai merge `4a6bdf9a` và `b7e2c324` vì cha của chúng đã nằm trong danh sách.
4. Ngữ cảnh nhân quả, đủ để có `context_scouting` và `before_context_reopened`: `0644f72b` rồi `4c90f6aa`, sau đó các sửa ngữ cảnh còn lại đến trước `e8ffc387`. `e8ffc387` là mốc refresh khác với gợi ý mới.
5. Hợp đồng observation và renderer: `f4a5e5e5`, `4954e9e3`, rồi `6bb80d63`. `6bb80d63` giữ hạn terminal khi refresh không tăng `validUntilMediaMs`.
6. File test của nhánh này, sau khi slice 1–5 đã ở master. Trước đó năm ca bỏ qua.

Không kéo vào chỉ để bật năm ca này:

- Scout pixel và VOD (`4c678698` đến `1a8c1ce0`), ranker và training (`fa8d66ae`, `839418e2`, `91fc1289`, `c67eb101`), augment và trang bị (`5ceef0eb` đến `60f0132e`), đo X11 và capture (`215f442f`, `aa44e03a`, `64af3719`).
- Báo cáo holdout `788613f1`, `fb309836`, `17326dd3`, `0c249f23`, `dd0b304e`, `bd78e2cb` là bằng chứng media, không cần cho năm ca tổng hợp.

## Fixture và IO còn thiếu

- Video, ảnh frame khóa, màn hình X11, phiên Windows thật. Không chạy và không sửa Lab RAM (`probe:ram`).
- File mp4 mà handoff Set 19 trỏ ra ngoài Git vẫn ngoài Git.
- `src/data/fixtures/set19-live-varus`, `set19-live-xp`, `set19-live-game2` có trên đối chứng nhưng năm ca này không đọc chúng.
- Không có validator JSON Schema trong repo.

## Cách tiếp tục

1. `git rev-parse HEAD` và `git merge-base HEAD origin/master` phải ra base `013450a6d57ad766401660e6999fa92f99cceb42`.
2. Trên nhánh này: `npm test`. Kỳ vọng 182 đạt, 5 bỏ qua, 0 lỗi.
3. Trên worktree tách tại `64af37199ddce6e07b6d2dba0e2464a7d234e464`, chép `src/replay/set19OrderingRegression.test.js` vào rồi chạy lệnh ở bảng trên.
4. Đọc file test trước khi đổi thứ tự slice.
