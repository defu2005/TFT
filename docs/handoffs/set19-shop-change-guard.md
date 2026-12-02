# Bàn giao: thu hồi gợi ý khi shop đổi

- Nhánh `codex/set19-shop-change-guard`, dựa trên `codex/set19-realtime-replay` từ `ded9fbd` trở đi.
- Node đợi Python/Tesseract hoàn tất chuẩn bị và Rust đọc frame nền rồi cấp một mốc `playbackStartMs` cho cả hai tiến trình. Hai tiến trình kiểm tra cùng PTS đầu và time base trước khi bắt đầu. Mỗi tiến trình phát theo hạn tính từ PTS gốc. Dòng `playbackStart` ghi mốc này, còn `emittedAtMediaMs` ghi thời điểm phát tương đối trên cùng đồng hồ.
- Detector xử lý từng frame nguồn. Mỗi ô dùng crop mở rộng theo chiều dọc, ảnh xám 16×16 và chuẩn hóa thứ hạng mức sáng. Khi nghi ngờ đổi, detector so hình sau khi căn dọc, sử dụng vùng chồng lấp để giảm ảnh hưởng của nền lộ ra khi thẻ dịch chuyển. Xác nhận nhiều ô đổi sau hai frame. Nếu chỉ một ô khác, đợi chín frame liên tiếp để loại animation thẻ rời crop rồi trở lại.
- `shopChange` ghi frame, PTS, time base, version, ô đổi và thời điểm detector xác nhận. Nếu đang có gợi ý, `invalidate` ghi thêm dấu thời gian phát JSONL và frame của gợi ý bị thu hồi. Kết quả OCR từ PTS trước phiên bản shop hiện tại bị loại bằng `staleOcrDropped` trước khi chấm gợi ý.
- Không đổi schema `tft.vod.input.v1` hay luật quyết định của engine.

## Lệnh chạy

Yêu cầu Rust stable, Python 3, Pillow, FFmpeg, FFprobe và Tesseract. Build detector một lần:

```bash
cargo test --locked --manifest-path rust/shop-change/Cargo.toml
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
```

Chạy replay 4 Hz và 10 Hz trên clip đã cắt từ VOD:

```bash
node scripts/replay-set19-hud.js --video /path/to/clip.mp4 \
  --profile scripts/hud-campaign/un33d-2946880569-1080p.json \
  --config src/data/fixtures/set19-live-roll/config.json \
  --planning-clip --assume-bench-space --stride 15 --rust-shop-guard > hud-replay-4hz.jsonl

node scripts/replay-set19-hud.js --video /path/to/clip.mp4 \
  --profile scripts/hud-campaign/un33d-2946880569-1080p.json \
  --config src/data/fixtures/set19-live-roll/config.json \
  --planning-clip --assume-bench-space --stride 6 --rust-shop-guard > hud-replay-10hz.jsonl
```

## Phân biệt bảng bán quân với đổi shop

Rust nhận diện bảng bán quân qua nền tối cùng mức sáng phủ ít nhất 90% mỗi vùng trong cả năm ô. Khi thấy bảng, detector ghi `shopCovered` với lý do `shop_panel_occluded` và giữ ảnh shop đã xác nhận. Replay thu hồi gợi ý với lý do `shop_covered` và chặn OCR trong thời gian che. Khi shop hiện lại, detector đối chiếu với ảnh đã giữ. Cùng nội dung thì chỉ ghi `shopVisible`. Nội dung khác phải qua ngưỡng xác nhận hiện tại rồi mới ghi một `shopChange`, tăng phiên bản và ghi `shopVisible` ở cùng frame. Chỉ OCR chụp từ PTS `shopVisible` trở đi mới được dùng. Các lần bỏ ghi `staleOcrDropped` kèm lý do `shop_covered`, `before_shop_reopened` hoặc `shop_version_changed`.

Chạy lại hai lệnh ở trên trên đúng segment 30:20–30:30 (SHA-256 bên dưới). Cả hai nhịp thấy bảng bán quân tại frame 525 và 553, rồi thấy shop cũ lại ở frame 536 và 564. Phiên bản vẫn là 6 qua cả hai lần. Đối chiếu từng báo đổi với các frame đã kiểm tra của clip. Sáu báo đổi đều là thay đổi nội dung. Bốn báo nhầm ở bản trước không còn, và đoạn hover Jax vẫn có 0 báo nhầm.

| OCR | Phát gợi ý frame 300 | Thu hồi khi roll | Trễ từ frame roll 308 | Lần che / báo đổi nhầm | Trễ thu hồi do che (hai lần) | OCR bỏ vì che / đổi nội dung |
|---|---:|---:|---:|---:|---:|---:|
| 4 Hz | 5.065 ms | 5.150 ms | +17 ms | 2 / 0 | 0 / 0 ms | 2 / 1 |
| 10 Hz | 5.060 ms | 5.150 ms | +17 ms | 2 / 0 | 0 / 5 ms | 5 / 4 |

Mỗi nhịp rơi 0 mẫu do quá nhịp. Tại cú roll, cả hai lượt phát gợi ý trước giao dịch và không phát lại gợi ý cũ sau thu hồi. Mẫu frame 306 ở 10 Hz trả về sau thu hồi và bị loại. Trong cả clip vẫn có một gợi ý cũ ở 10 Hz trước khi detector xác nhận ô Briar đã đổi (frame 186, phát tại 3.154 ms, sau mốc 3.150 ms). Ở 10 Hz, mẫu frame 522 và 552 chụp trước khi che bị loại khi trả về trong lúc che, còn mẫu frame 534 chụp lúc che bị loại khi trả về sau khi mở. Ca nội dung đổi trong lúc che và OCR chụp trước khi che nhưng trả về sau khi mở cùng nội dung được kiểm tra bằng dữ liệu tổng hợp. Nhận diện vùng che đã được đo trên bảng bán quân tối của profile này. Các lớp che khác màu hoặc chỉ che một phần chưa được kiểm chứng.

Kiểm thử lần này dùng `cargo test --locked --manifest-path rust/shop-change/Cargo.toml` (10 đạt), `npm test` (215 đạt) và `PYTHONPATH=scripts python3 -m unittest -v test_set19_replay_sync test_set19_hud test_hud_ocr` (18 đạt, 5 bỏ qua vì thiếu `TFT_SET18_ART_ZIP`). Các test FFmpeg và Rust dùng bản release build theo lệnh ở trên.

## Số đo VOD trước khi phân biệt bảng bán quân

Đo ở tốc độ 1× trên segment gốc 30:20–30:30 của Twitch VOD `2946880569`, 1920×1080, 60 fps, 600 frame. SHA-256 của clip là `1c6041d9bb725c67e9de35997e16c70f75cd7c217c931012f867c8518304db6d`, khớp fixture `set19-live-roll`. Stream video có PTS đầu 1884033000, time base 1/1000000. Nhãn reroll có sẵn ở frame 308, PTS 1889166000, tương ứng 5.133 ms từ đầu clip. Nhãn dùng để chấm sau replay.

| OCR | Phát gợi ý frame 300 (ms) | Thu hồi khi roll (ms) | Trễ so với frame 308 | Gợi ý cũ đến muộn tại roll / cả clip | Báo đổi nhầm | OCR cũ bị loại / mẫu rơi do quá nhịp |
|---|---:|---:|---:|---:|---:|---:|
| 4 Hz | 5.056 | 5.150 | +17 ms | 0 / 0 | 4 | 2 / 0 |
| 10 Hz | 5.066 | 5.150 | +17 ms | 0 / 1 | 4 | 7 / 0 |

Mỗi nhịp có 10 báo đổi, tất cả từ đúng thời điểm frame trở đi. So ảnh quanh từng báo đổi cho thấy sáu thay đổi nội dung tại các frame 73, 189, 224, 308, 361 và 455. Bốn báo nhầm ở 526, 537, 554 và 565 là hai lần bảng bán quân che shop rồi mở lại. Chúng thu hồi một gợi ý ở 4 Hz và hai gợi ý ở 10 Hz. Kiểm tra các frame 346–356 cho thấy Jax nhô lên rồi xuất hiện lại, với 0 báo đổi trong đoạn này ở cả hai nhịp. Khi Jax thật sự rời ô tại frame 361, detector xác nhận ở 369, trễ 134 ms theo PTS. Ca Briar mất khỏi một ô ghi nhận trễ 133 ms (189 → 197).

Gợi ý cũ được tính khi PTS ảnh nằm trước mốc shop đổi và dấu thời gian phát từ mốc đó trở đi. Gợi ý muộn duy nhất ở 10 Hz dùng ảnh frame 186, phát ở 3.159 ms, sau khi ô Briar trống ở 3.150 ms và trước lần xác nhận ở 3.283 ms. Ở cú roll được gắn nhãn, OCR 10 Hz đã loại mẫu frame 306. Gợi ý từ frame trước phiên bản đã xác nhận không xuất hiện lại sau lệnh thu hồi. Thời gian chạy cả lượt gồm chuẩn bị lần lượt là 13,58 s và 13,04 s trên Cloud.

## Số đo tổng hợp trước lần sửa đồng hồ

Các kết quả dưới đây thuộc phiên bản trước lần dùng chung mốc playback.

Video kiểm soát dài 10 giây, 1920×1080, 60 fps. Các nhãn của clip tổng hợp được dùng sau lượt chạy để tính sự kiện nhầm. Clip có shop đứng yên 0–5 s, con trỏ trên một ô 2–3 s, vệt sáng tăng độ sáng toàn shop 4–5 s, rồi bốn ô đổi ở 5 s. Cả bốn lượt chạy theo PTS ở tốc độ 1×.

| OCR | Mã | Mẫu chụp / OCR chấp nhận | Kết quả cũ bị loại | Mẫu bị rơi | OCR p50/p95 (ms) | Ảnh tới kết quả OCR p50/p95 (ms) | Đổi shop / nhầm lúc shop đứng yên |
|---|---|---:|---:|---:|---:|---:|---:|
| 4 Hz | Trước (`ded9fbd`) | 40 / 40 | 0 | 0 | 13,0 / 39,3 | 13,3 / 39,3 | Không có detector |
| 4 Hz | Sau | 40 / 39 | 1 | 0 | 11,8 / 48,7 | 12,8 / 48,8 | 1 ở 5,017 s; 0 nhầm |
| 10 Hz | Trước (`ded9fbd`) | 100 / 100 | 0 | 0 | 13,3 / 41,7 | 12,9 / 41,9 | Không có detector |
| 10 Hz | Sau | 100 / 96 | 4 | 0 | 12,1 / 41,6 | 12,8 / 41,8 | 1 ở 5,017 s; 0 nhầm |

Detector đọc 600 frame/10 giây ở 60 Hz. Thay đổi tổng hợp bắt đầu ở 5,000 s; tín hiệu được xác nhận tại frame 301, PTS 77056, time base 1/15360 (5,017 s), trễ 16,7 ms. Các bản ghi OCR cũ bị loại là những request chụp tại PTS 72192, 73728, 75264 và 76800 khi version còn 0. Thời gian chạy toàn lượt là 11,14 s ở 4 Hz và 11,05 s ở 10 Hz, tính cả khởi tạo.

Ảnh tổng hợp không chứa HUD có thể đọc được nên không phát gợi ý thật; số lần thu hồi đang hiệu lực trong lượt video là 0, và độ trễ thu hồi gợi ý thật chưa đo. Test version gate mô phỏng đúng thứ tự OCR chụp trước PTS đổi nhưng trả về sau đó: đường cũ sẽ chấp nhận một kết quả shop cũ, đường mới loại nó và không phát gợi ý cũ lại. Dòng thu hồi thực tế ghi PTS ảnh cùng thời điểm JSONL phát để đo độ trễ khi có gợi ý đang hiện.

Unit test detector có 0 phát hiện nhầm trên cursor nhỏ, vệt sáng rộng di chuyển giữa các ô và thay đổi sáng/contrast đều; một ô shop đổi bền được nhận sau hai frame. Đây là kiểm tra tổng hợp, không phải tỷ lệ nhầm trên VOD. Hiệu ứng rộng giữ nguyên cùng một ô, chuyển cảnh và nén hình vẫn cần đối chiếu bằng clip gốc.

## Kiểm thử trước khi phân biệt bảng bán quân

- `cargo test --locked --manifest-path rust/shop-change/Cargo.toml` chạy 7 test. Có các ca thẻ nhô rồi hạ xuống, thẻ rời crop một lúc, một ô thực sự đổi và nhiều ô đổi.
- `npm test` chạy 213 test. Hai test gọi luồng replay với tiến trình mô phỏng để kiểm tra OCR khởi động chậm và OCR trả muộn sau khi gợi ý cũ đã được thu hồi.
- Sau khi build bản release, chạy `PYTHONPATH=scripts python3 -m unittest -v test_set19_replay_sync test_set19_hud test_hud_ocr`. Kết quả 17 đạt trong 22 test, 5 ca cần `TFT_SET18_ART_ZIP` được bỏ qua. Test video dùng FFmpeg và Rust thật với PTS đầu 2000, tạo thẻ dịch dọc rồi thay nội dung đúng một ô.
