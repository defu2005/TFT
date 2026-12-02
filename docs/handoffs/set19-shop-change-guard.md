# Bàn giao: thu hồi gợi ý khi shop đổi

- Nhánh `codex/set19-shop-change-guard`, dựa trên `codex/set19-realtime-replay` từ `ded9fbd` trở đi.
- Bộ dò Rust so shop ở mỗi frame nguồn; replay OCR tiếp tục chạy ở stride riêng. Trên VOD 60 fps, `--stride 15` cho 4 Hz, `--stride 6` cho 10 Hz. So sánh ảnh dùng mẫu xám 16×16 mỗi ô, chuẩn hóa thứ hạng mức sáng trong từng ô, ngưỡng đổi ít nhất 38% điểm ảnh ở mức 28 cùng sai khác trung bình 20, giữ tín hiệu qua hai frame.
- Khi detector xác nhận đổi, `shopChange` ghi frame, PTS, time base, version, ô đổi và thời điểm nhận. Nếu đang có gợi ý, dòng `invalidate` kèm `imageAt` cùng frame/PTS/time base, PTS media, `detectedAtMs` và thời điểm phát JSONL. Mỗi HUD OCR được gán version theo PTS lúc chụp; kết quả từ version cũ thành `staleOcrDropped`.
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
  --planning-clip --assume-bench-space --stride 15 > hud-replay-4hz.jsonl

node scripts/replay-set19-hud.js --video /path/to/clip.mp4 \
  --profile scripts/hud-campaign/un33d-2946880569-1080p.json \
  --config src/data/fixtures/set19-live-roll/config.json \
  --planning-clip --assume-bench-space --stride 6 > hud-replay-10hz.jsonl
```

## Đo trước/sau

VOD Un33d `2946880569` quanh 30:25 không có trong workspace. HTTPS tới Twitch bị proxy chặn với `403 CONNECT tunnel failed`; fixture `set19-live-roll` chỉ có `input.json` và `config.json`, không có clip hoặc ảnh. Vì vậy số dưới đây là từ video kiểm soát 10 giây, 1920×1080, 60 fps tạo trong `/tmp`, không phải VOD thật. Các nhãn của clip tổng hợp được dùng sau lượt chạy để tính sự kiện nhầm. Clip có shop đứng yên 0–5 s, con trỏ trên một ô 2–3 s, vệt sáng tăng độ sáng toàn shop 4–5 s, rồi bốn ô đổi ở 5 s. Cả bốn lượt chạy theo PTS ở tốc độ 1×.

| OCR | Mã | Mẫu chụp / OCR chấp nhận | Kết quả cũ bị loại | Mẫu bị rơi | OCR p50/p95 (ms) | Ảnh tới kết quả OCR p50/p95 (ms) | Đổi shop / nhầm lúc shop đứng yên |
|---|---|---:|---:|---:|---:|---:|---:|
| 4 Hz | Trước (`ded9fbd`) | 40 / 40 | 0 | 0 | 13,0 / 39,3 | 13,3 / 39,3 | Không có detector |
| 4 Hz | Sau | 40 / 39 | 1 | 0 | 11,8 / 48,7 | 12,8 / 48,8 | 1 ở 5,017 s; 0 nhầm |
| 10 Hz | Trước (`ded9fbd`) | 100 / 100 | 0 | 0 | 13,3 / 41,7 | 12,9 / 41,9 | Không có detector |
| 10 Hz | Sau | 100 / 96 | 4 | 0 | 12,1 / 41,6 | 12,8 / 41,8 | 1 ở 5,017 s; 0 nhầm |

Detector đọc 600 frame/10 giây ở 60 Hz. Thay đổi tổng hợp bắt đầu ở 5,000 s; tín hiệu được xác nhận tại frame 301, PTS 77056, time base 1/15360 (5,017 s), trễ 16,7 ms. Các bản ghi OCR cũ bị loại là những request chụp tại PTS 72192, 73728, 75264 và 76800 khi version còn 0. Thời gian chạy toàn lượt là 11,14 s ở 4 Hz và 11,05 s ở 10 Hz, tính cả khởi tạo.

Ảnh tổng hợp không chứa HUD có thể đọc được nên không phát gợi ý thật; số lần thu hồi đang hiệu lực trong lượt video là 0, và độ trễ thu hồi gợi ý thật chưa đo. Test version gate mô phỏng đúng thứ tự OCR chụp trước PTS đổi nhưng trả về sau đó: đường cũ sẽ chấp nhận một kết quả shop cũ, đường mới loại nó và không phát gợi ý cũ lại. Dòng thu hồi thực tế ghi PTS ảnh cùng thời điểm JSONL phát để đo độ trễ khi có gợi ý đang hiện.

Unit test detector có 0 phát hiện nhầm trên cursor nhỏ, vệt sáng rộng di chuyển giữa các ô và thay đổi sáng/contrast đều; một ô shop đổi bền được nhận sau hai frame. Đây là kiểm tra tổng hợp, không phải tỷ lệ nhầm trên VOD. Hiệu ứng rộng giữ nguyên cùng một ô, chuyển cảnh và nén hình vẫn cần đối chiếu bằng clip gốc.

## Kiểm thử

- Rust: 4 đạt.
- `npm test`: 211 đạt, 0 lỗi.
- `PYTHONPATH=scripts python3 -m unittest -v test_set19_hud test_hud_ocr`: 16 đạt, 5 bỏ qua (21 tổng) do thiếu `TFT_SET18_ART_ZIP` cho các bài kiểm tra ảnh Set 18.
- VOD thật, chất lượng gợi ý theo giao dịch đã gắn nhãn, false invalidation trên VOD và độ trễ thu hồi đang hiệu lực chưa đo được.
