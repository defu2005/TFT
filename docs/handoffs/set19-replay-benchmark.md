# Benchmark replay Set 19

Dùng runner ở nhánh benchmark để chấm cả commit cũ lẫn commit mới. Runner dùng các fixture của chính nhánh benchmark để chấm sau khi kết thúc replay. Replay chỉ nhận media, profile và config của checkout được đo.

## Chuẩn bị và chạy

Khôi phục `buy.mp4`, `free.mp4`, `paid.mp4` và `scarra.ts` theo [bàn giao trước](set19-shop-freshness.md). Đặt cả bốn file vào một thư mục media. Cần Node, Python 3.11+, FFmpeg, Tesseract và bản release khóa dependency của bộ dò Rust tại mỗi checkout.

```sh
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
python3 scripts/benchmark-set19-shop-freshness.py run \
  --media-dir "$MEDIA" --output-dir "$OUT/current"
```

Bỏ danh sách ca để chạy toàn bộ. Dùng `--repeat 3 paid` để chạy ba lượt roll trả phí. Thêm `--stride 15` để thử 4 Hz trên nguồn 60 FPS. Mặc định stride 6, tốc độ 1× và tuổi mẫu 250 ms. Chạy từng lượt tuần tự và giữ nguyên cấu hình khi đối chiếu độ trễ.

```sh
BASE=$(mktemp -d)
git archive 0a1220dfaedc3019c4a7c941820623ff94239605 | tar -x -C "$BASE"
cargo build --release --locked --manifest-path "$BASE/rust/shop-change/Cargo.toml"
python3 scripts/benchmark-set19-shop-freshness.py run \
  --checkout "$BASE" --revision 0a1220dfaedc3019c4a7c941820623ff94239605 \
  --media-dir "$MEDIA" --output-dir "$OUT/base" buy free paid paid paid scarra
python3 scripts/benchmark-set19-shop-freshness.py run \
  --media-dir "$MEDIA" --output-dir "$OUT/after" buy free paid paid paid scarra
python3 scripts/benchmark-set19-shop-freshness.py compare \
  "$OUT/base/report.json" "$OUT/after/report.json" --output "$OUT/compare.json"
```

Mỗi lần chạy xuất JSON, Markdown, log JSONL, stderr và trạng thái tiến trình cho từng lượt. Kết quả ghi SHA, nhánh, trạng thái worktree, phiên bản công cụ, SHA-256 của fixture/profile/config và lịch chạy thực tế. So sánh yêu cầu cùng tập ca, thứ tự, stride và checksum của đầu vào. Có thể so hai SHA khác nhau. Một ca lỗi không ngăn các ca sau chạy. Mã thoát `0` là đạt, `1` là có hồi quy hoặc còn thiếu dữ liệu, `2` là lỗi thiết lập lệnh hoặc không thể so hai báo cáo.

`missing_media` và `media_hash_mismatch` được báo riêng. FFprobe đối chiếu kích thước, time base, số frame, PTS đầu và các mốc của fixture trước khi phát. `invalid_fixture` báo dữ liệu tham chiếu không khớp. `execution_error` báo lỗi worker, JSONL lỗi hoặc bản ghi sai đồng hồ. `insufficient_data` dành cho ca thiếu bằng chứng để chấm. `regression` dành cho ca đủ dữ liệu nhưng không đạt tiêu chí chức năng.

## Cách đọc báo cáo

- Hành động đúng trước giao dịch yêu cầu PTS của ảnh và thời điểm phát đều trước giao dịch. Giá phải khớp. Ca mua còn cần đúng ô và ID đã gắn nhãn.
- Còn hiệu lực nghĩa là gợi ý đúng vẫn hiện tại mốc giao dịch, thời hạn chưa hết và chưa bị thay hay thu hồi. Varus được gợi ý đúng trước khi tooltip che bench. Ca này cần ghi nhận thu hồi khi thiếu bằng chứng, nên không yêu cầu gợi ý còn hiệu lực đến giao dịch thật.
- Gợi ý cũ là gợi ý từ ảnh trước mốc đổi nhưng phát bằng hoặc sau mốc đó. Chỉ chấm tại các mốc có nhãn. Scarra chấm ba refresh đã biết, sáu cặp che/hiện trong bàn giao và số lần báo đổi trong khoảng đứng yên frame 1200–1799. Các mốc ngoài phạm vi giữ dạng chưa chấm.
- Mẫu OCR nhận được gồm bản ghi HUD đã phát và mẫu cũ bị loại. Số giữ có thể trùng số loại. Độ bao phủ dùng số khung dự kiến theo stride. Báo cả số được phát, số bị bỏ nhịp và số lượt nhận được.
- p50/p95 dùng hạng làm tròn lên và báo số mẫu. Độ trễ gợi ý tính từ PTS ảnh đến lúc phát. Độ trễ thu hồi tính từ mốc có nhãn đến lúc thu hồi. Đường benchmark so sánh độ trễ theo từng lượt và chỉ kết luận hồi quy chức năng, vì độ trễ còn phụ thuộc môi trường Cloud.

Có thể mở rộng bằng `--manifest cases.json`. Manifest khai báo tên mới, media, profile, fixture và loại hành động muốn chấm. Ví dụ cho nhánh đã hỗ trợ replay XP:

```json
{
  "xp": {
    "video": "xp.mp4",
    "profile": "un33d-2946880569-1080p.json",
    "fixture": "set19-live-xp",
    "config": "config.json",
    "actions": ["buy_xp"]
  }
}
```

Ví dụ chỉ cấu hình bộ chấm và không tự bật hỗ trợ XP trong runtime. Với ca đã có trace, giữ lệnh `summarize` để đọc từng JSONL. Dùng cùng manifest nếu ca đến từ manifest bổ sung.

```sh
python3 -m unittest discover -s scripts -p 'test_set19_replay_benchmark.py'
```

## Kết quả trên bốn clip gốc

Đo tuần tự trên cùng môi trường Cloud, ở 10 Hz, cùng media và cấu hình. Bản nền `0a1220d` dùng mã replay trước sửa freshness. Bản đo `fb30983` dùng runtime `487185c`. Mỗi ca dưới đây đã kiểm tra SHA-256, time base và PTS.

| Ca | Kết quả bản đo | p95 bản nền (ms) | p95 bản đo (ms) |
| --- | --- | ---: | ---: |
| Mua Varus | Gợi ý đúng ô 1 giá 1 vàng, thu hồi do tooltip che bench trước giao dịch | 65 | 64 |
| Roll miễn phí | Gợi ý 0 vàng còn hiệu lực ở giao dịch, thu hồi sau 16 ms | 65 | 67 |
| Roll trả phí, 3 lượt | Gợi ý 2 vàng còn hiệu lực cả ba lượt, thu hồi sau 17 ms | 57 / 59 / 71 | 62 / 76 / 58 |
| Scarra | 3/3 refresh, 6/6 cặp che/hiện cùng phiên bản, 0 báo đổi trong đoạn đứng yên | — | — |

Bản nền phát một gợi ý cũ ở lượt roll trả phí thứ nhất và thứ ba. Bản đo có 0 gợi ý cũ ở cả ba lượt. Tổng cộng nhận đủ 900/900 mẫu OCR ở mỗi bản, bao gồm cả mẫu bị detector loại. Chênh lệch p95 dao động theo lượt. Phép đo chỉ kết luận trên mốc có nhãn và không đặt ngưỡng cứng cho độ trễ.

Kiểm thử đạt 225 Node, 10 Rust và 34 Python, gồm 13 test benchmark. Năm test Python Set 18 bỏ qua vì thiếu bộ ảnh. Log và báo cáo đầy đủ lưu ngoài Git tại `/workspace/scratch/set19-benchmark-runs/`.
