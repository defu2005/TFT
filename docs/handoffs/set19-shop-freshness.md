# Bàn giao chống gợi ý shop cũ trong replay Set 19

Nhánh `codex/set19-shop-freshness` dựa trên `codex/set19-shop-reader` tại `0a1220dfaedc3019c4a7c941820623ff94239605`. Phạm vi là replay offline ở tốc độ 1×, stride 6 trên nguồn 60 FPS, Rust guard và tuổi mẫu mặc định 250 ms. Baseline chạy từ bản xuất Git của commit nền. [Bàn giao detector trước đó](set19-shop-change-guard.md)

## Cơ chế

Rust báo còn nghi vấn đổi shop hay đã xử lý xong từng frame. Python gắn PTS và hạn đến frame kế tiếp từ đồng hồ nguồn chung. Node giữ OCR khi detector chưa xử lý tới khoảng PTS đang phát hoặc khi shop đang chờ xác nhận. Node kiểm tra lại tiến độ và tuổi mẫu sau khi tính quyết định. Sự kiện đổi, che và hiện shop được áp dụng trước khi xét các mẫu đang giữ. Khi shop hiện lại, chỉ OCR từ PTS hiện lại được dùng. Khi luồng đóng hoặc lỗi, replay dọn hàng đợi và thu hồi gợi ý. Các nhãn giao dịch chỉ được đọc trong bước chấm benchmark.

Test với thứ tự worker cố định tái hiện lỗi trên mã nền. OCR trả về sau khi frame đổi đã đến hạn nhưng trước khi detector báo nghi vấn. Mã nền phát 1 gợi ý trong khi phép thử yêu cầu 0. Bản sửa giữ mẫu rồi loại khi shop đổi. Kiểm thử cũng bao gồm OCR đến sau xác nhận, đổi hạn giữa lúc tính quyết định, nhiều mẫu chờ lúc che, hiện lại shop cũ hoặc shop mới, mẫu hết tuổi, lỗi hoặc đóng worker và chế độ chỉ OCR.

## Đo trên media gốc

Cả bốn tệp 1920×1080 60 FPS khớp `source.media_sha256` trong fixture. Ba clip Un33d dùng time base 1/1.000.000. Scarra dùng 1/90.000. Các lượt replay chạy tuần tự. Tính p95 theo hạng 95% làm tròn lên, trên tất cả gợi ý được phát của từng lượt. OCR trả về gồm mẫu được chấp nhận và mẫu bị loại. Số mẫu giữ có thể trùng với số mẫu loại. Số gợi ý cũ tính theo PTS chụp trước nhãn và thời điểm phát từ khi nhãn xuất hiện. Mốc thu hồi tính từ tooltip ở ca mua và từ frame giao dịch ở hai ca roll.

| Ca và lượt | OCR trả về / giữ / loại | Gợi ý cũ | p95 ảnh → gợi ý (ms) | Trễ thu hồi (ms) |
| --- | ---: | ---: | ---: | ---: |
| Mua Varus, trước | 100 / 0 / 12 | 0 | 70 | 88 |
| Mua Varus, sau | 100 / 15 / 14 | 0 | 61 | 86 |
| Roll 0 vàng, trước | 200 / 0 / 30 | 0 | 65 | 17 |
| Roll 0 vàng, sau | 200 / 28 / 38 | 0 | 71 | 16 |
| Roll 2 vàng, trước 1 | 100 / 0 / 8 | 0 | 71 | 17 |
| Roll 2 vàng, trước 2 | 100 / 0 / 8 | 0 | 63 | 17 |
| Roll 2 vàng, trước 3 | 100 / 0 / 8 | 0 | 95 | 17 |
| Roll 2 vàng, trước 4 | 100 / 0 / 9 | 0 | 62 | 17 |
| Roll 2 vàng, trước 5 | 100 / 0 / 9 | 0 | 70 | 17 |
| Roll 2 vàng, trước 6 | 100 / 0 / 8 | 0 | 65 | 17 |
| Roll 2 vàng, sau 1 | 100 / 13 / 12 | 0 | 65 | 17 |
| Roll 2 vàng, sau 2 | 100 / 17 / 11 | 0 | 96 | 17 |
| Roll 2 vàng, sau 3 | 100 / 13 / 12 | 0 | 104 | 17 |
| Scarra, trước | 294 / 0 / 36 | 0 | — | — |
| Scarra, sau | 300 / 42 / 51 | 0 | — | — |

p95 thời gian chờ từ lúc Node nhận OCR đến lúc phát là 1 ms ở mỗi lượt Un33d sau sửa. OCR bỏ 6 mẫu do trễ nhịp ở lượt Scarra trước và 0 ở các lượt còn lại. Config của Scarra dùng để chạy cùng luồng detector. Webcam che giá roll và replay Scarra phát 0 gợi ý. [Fixture Un33d mua](../../src/data/fixtures/set19-live-varus/input.json) · [roll 0 vàng](../../src/data/fixtures/set19-live-game2/input.json) · [roll 2 vàng](../../src/data/fixtures/set19-live-roll/input.json) · [Scarra](../../src/data/fixtures/set19-independent-scarra/input.json)

- **Mua Varus**. Sau sửa, OCR frame 510 về ở 8.548 ms và gợi ý mua Varus ô 1 giá 1 vàng phát cùng mốc. Tooltip bắt đầu che bench ở frame 514, PTS `652599000`. Frame 516 thu hồi gợi ý tại 8.652 ms và báo `bench_vacancy_unobserved`. Giao dịch có nhãn ở frame 554.
- **Roll 0 vàng**. Sau sửa, OCR frame 660 về và gợi ý roll giá 0 vàng phát ở 11.046 ms. Giao dịch ở frame 666, PTS `3705133000`. Rust xác nhận ở frame 667, PTS `3705149000`, và replay thu hồi tại 11.116 ms.
- **Roll 2 vàng**. Cả chín lượt trong bảng phát gợi ý hợp lệ giá 2 vàng từ frame 300, PTS `1889033000`. Frame 308 có nhãn đổi shop ở PTS `1889166000` (5.133 ms). Rust xác nhận tại frame 309, PTS `1889183000` (5.150 ms theo PTS, thời điểm worker báo từ 5.150,243 đến 5.150,378 ms). Cả sáu lượt nền nhận frame 306 sau xác nhận. Hồi quy thứ tự worker chứng minh lỗi trên mã nền. Một lượt bổ sung trên bản sửa quan sát trực tiếp OCR đến giữa hai mốc trên media gốc.

### Ca roll 2 vàng từng lượt

Frame OCR 306 có PTS `1889133000`, tức 5.100 ms. Mọi lượt loại frame 306 với lý do `shop_version_changed`, phiên bản lúc chụp 3 và phiên bản lúc loại 4. Baseline chạy nguyên mã nền nên thời gian OCR về là thời điểm bộ thu log ngoài tiến trình nhận dòng loại. Số này có thể trễ hơn lúc Node thực nhận, đặc biệt ở lượt trước 5. Các lượt sau ghi thời điểm Node nhận trực tiếp.

| Lượt | Phát frame 300 (ms) | OCR frame 306 về (ms) | Loại frame 306 (ms) | Tuổi lúc loại (ms) |
| --- | ---: | ---: | ---: | ---: |
| Trước 1 | 5062 | ~5159,909 | 5159 | 59 |
| Trước 2 | 5053 | ~5152,051 | 5151 | 51 |
| Trước 3 | 5057 | ~5157,527 | 5157 | 57 |
| Trước 4 | 5061 | ~5154,868 | 5154 | 54 |
| Trước 5 | 5048 | ~5153,491 | 5150 | 50 |
| Trước 6 | 5055 | ~5156,339 | 5156 | 56 |
| Sau 1 | 5059 | 5152 | 5152 | 52 |
| Sau 2 | 5062 | 5157 | 5157 | 57 |
| Sau 3 | 5059 | 5152 | 5152 | 52 |

Ở lượt bổ sung `after/paid-2.jsonl`, Node ghi `ocrHeld` với lý do `shop_change_pending` lúc 5.147 ms, rồi loại sau 3 ms chờ. Lượt này chạy trước khi bổ sung chặn dữ liệu đến sau lỗi worker. Ba lượt ở bảng chạy lại trên mã cuối. Số 0 trong bảng áp dụng cho các giao dịch đã gắn nhãn. Độ bao phủ trên VOD có layout hay hiệu ứng che khác chưa được đo.

### Scarra

Detector xác nhận đủ 3/3 refresh ở frame 3, 30 và 179, một frame sau các nhãn 2, 29 và 178. Cả trước và sau có 0 `shopChange` tại frame 1200–1799. Đối chiếu 33 ảnh crop ở độ phân giải gốc quanh các mốc cho thấy sáu lần bảng bán quân che và hiện đúng frame bên dưới. Phiên bản giữ nguyên qua cả sáu lần. Trích ảnh và lập chỉ mục PTS mất 9,253 giây. Phép kiểm tra này chấm các mốc nêu trên và đoạn shop đứng yên. Các báo đổi khác trước frame 1200 chưa có nhãn đầy đủ.

| Che → hiện (frame) | PTS che → hiện | Phiên bản |
| --- | --- | ---: |
| 284 → 298 | 168008940 → 168029910 | 10 |
| 1021 → 1047 | 169114410 → 169153470 | 32 |
| 1087 → 1101 | 169213410 → 169234380 | 32 |
| 1112 → 1122 | 169250850 → 169265970 | 32 |
| 1149 → 1164 | 169306380 → 169328880 | 32 |
| 1744 → 1762 | 170198910 → 170225910 | 32 |

## Chạy lại

Media, log JSONL, tóm tắt và ảnh đối chiếu lưu ngoài Git tại `/workspace/scratch/tft-set19-freshness/`, trong `media/`, `before/`, `verified/`, `after/` và `scarra-visual/`. Khi khôi phục media, lấy playlist 1080p60 bằng `yt-dlp --skip-download --dump-single-json <VOD_URL>`. Dùng `buy.mp4`, `paid.mp4`, `free.mp4` cho các khoảng Un33d 580–590, 1820–1830 và 3630–3650 giây. Ghép byte phần `EXT-X-MAP` trước một, một và hai fragment tương ứng. `scarra.ts` ghép ba segment 1800–1830 giây. Lệnh benchmark đối chiếu SHA-256 trước khi dùng media. [Khôi phục Un33d](../set19-shop-reader.md) · [Khôi phục Scarra](../set19-independent-hud-validation.md)

```bash
cd /workspace/TFT
export CARGO_HOME=/workspace/scratch/tft-cargo
export RUSTUP_HOME=/workspace/scratch/tft-rustup
export PATH="$CARGO_HOME/bin:/workspace/scratch/tft-venv/bin:$PATH"
run=/workspace/scratch/tft-set19-freshness
baseline=$(mktemp -d "$run/rebuild-baseline.XXXXXX")
git archive 0a1220dfaedc3019c4a7c941820623ff94239605 | tar -x -C "$baseline"
cargo build --release --locked --manifest-path "$baseline/rust/shop-change/Cargo.toml"
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
python3 scripts/benchmark-set19-shop-freshness.py run --checkout "$baseline" \
  --media-dir "$run/media" --output-dir "$run/recheck-before" paid paid paid buy free scarra
python3 scripts/benchmark-set19-shop-freshness.py run \
  --media-dir "$run/media" --output-dir "$run/recheck-after" paid paid paid buy free scarra
python3 scripts/benchmark-set19-shop-freshness.py summarize \
  "$run"/recheck-before/*.jsonl "$run"/recheck-after/*.jsonl
```

Kiểm thử với Node 24.22.3, Python 3.12.14, Rust 1.100.1, FFmpeg 7.1.5 và Tesseract 5.5.0.

- `npm test` đạt 225, lỗi 0, bỏ qua 0.
- `cargo test --locked --manifest-path rust/shop-change/Cargo.toml` đạt 10, lỗi 0, bỏ qua 0. Build release locked cũng đạt.
- `TFT_SET18_ART_ZIP="$run/media/set18-art.zip" PYTHONPATH=scripts python3 -m unittest discover -v -s scripts -p 'test*.py'` đạt 26, lỗi 0, bỏ qua 0. ZIP ảnh Set 18 lấy từ commit ghim trong tài liệu HUD. [Nguồn ảnh](../hud-reader.md)
- CLI chạy riêng OCR trên `buy.mp4` với cùng profile, config và stride, bỏ cờ `--rust-shop-guard`, đọc đủ 100 mẫu và phát gợi ý mua Varus giá 1 vàng. Log ở `ocr-only-buy.jsonl`.
