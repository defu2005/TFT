# Độ ổn định replay scout Set 19 dưới tải

Nhánh `codex/set19-scout-replay-under-load` bắt đầu tại `124a7a6d380f78bfb9f351fcf7c43780d44ff454` trên `codex/set19-scout-positioning`. Ca kiểm thử dương là fixture 444 frame dựng từ ảnh VOD. Un33d 1.800 frame giữ vai trò đối chứng thật với roster một phần. Cả hai dùng profile và nhãn đã khóa của pilot. SHA-256 của fixture đã chạy là `60df71ef1c1625e26da28e4e10148d2cb5602d6b49af8f7cbacc0ff6f9fe98a2`. SHA-256 của profile dựng là `cb687b6899dfad18cbca57a788eb6f5d7f822bfc8c93cd7ce00c8e61fd8b55b5`. [Bàn giao pilot, PTS và checksum](set19-scout-positioning.md)

## Tái hiện và nguyên nhân

Cloud có affinity CPU 0–4 và quota cgroup `400000 100000`, tương đương bốn CPU. Chạy tuần tự các lượt replay 1×, OCR stride 6 trên nguồn 60 FPS, `OMP_THREAD_LIMIT=1`. Dùng hai tiến trình GNU `yes > /dev/null` suốt lượt để tạo tải vừa và năm tiến trình cho ca quá tải. Log ghi thời lượng, số CPU, quota và `cpu.stat` trước/sau mỗi lượt. Các lượt chạy riêng không khởi động tiến trình tải.

Lượt tải vừa số 1 cho thấy nguyên nhân theo cả đồng hồ nguồn lẫn đồng hồ phát. Các cột thời gian dưới đây tính từ lúc đồng hồ 1× bắt đầu. PTS của fixture có time base 1/15360.

| Bản | Mốc | PTS | Giờ ảnh nguồn | Đọc RGB / detector xong / Node nhận | Guard và đầu ra |
| --- | --- | ---: | ---: | --- | --- |
| Nền | Varus đổi ô, frame 228 | `58368` | 3.800 ms | — / 4.241 ms / — | Ghi revision ở 4.242 ms. |
| Nền | Xác nhận sân mình, frame 273 | `69888` | 4.550 ms | — / 5.233 ms / — | Hạn context tính từ PTS là 4.583 ms. Node ghi timeout ở 5.234 ms. |
| Nền | OCR frame 276 | `70656` | 4.600 ms | — / 5.301 ms / — | OCR về 4.711 ms, chờ vì `detector_behind`, bị loại `state_expired_before_emit` tại 5.051 ms. |
| Sửa | Varus đổi ô, frame 228 | `58368` | 3.800 ms | 2.288 / 2.293 / 2.293 ms | Áp dụng frame ở 3.802 ms, ghi revision ở 3.803 ms. |
| Sửa | Xác nhận sân mình, frame 273 | `69888` | 4.550 ms | 3.072 / 3.077 / 3.077 ms | Guard mở ở 4.550 ms. |
| Sửa | OCR frame 276, bằng chứng bàn mình frame 288 | `70656`, `73728` | 4.600 và 4.800 ms | 3.334 / 3.339 / 3.339 ms cho frame 288 | OCR về ở 4.801 ms. Phát ở 4.803 ms với context frame 288 và cùng revision scout. |
| Sửa | Scout tiếp, frame 342 | `87552` | 5.700 ms | — | Thu hồi gợi ý xếp cờ ở 5.701 ms với lý do `context_scouting`. |

Mã nền ghi thời điểm detector trả kết quả và Node phát bản ghi. Dấu gạch trong bảng đánh dấu các đồng hồ chưa có trường riêng ở mã nền.

Ở mã nền, Python đọc ảnh RGB, xác nhận PTS, rồi xử lý detector khi frame tới thời điểm phát. Khi nguồn RGB chậm, detector xử lý tuần tự từng frame muộn và chuyển tiếp độ trễ sang frame tiếp theo. Với CPU bị tranh chấp, đọc dữ liệu RGB là phần chậm nhất quan sát được. Thử tăng lead lên 300 ms mà chưa đệm trước khi phát vẫn bỏ lỡ các gợi ý. Một lượt thử tải vừa có khoảng trễ đọc ảnh 1.546 ms ở frame 271, thêm 4 ms để phân loại. Độ trễ giữa lúc worker trả kết quả và Node nhận xấp xỉ một nhịp đồng hồ ms.

## Sửa và kiểm tra thứ tự

- Detector scout chuẩn bị tối đa hai giây frame theo PTS trước lúc bắt đầu đồng hồ chung, rồi tiếp tục giữ tối đa hai giây dữ kiện phía trước. Bộ đệm chứa kết quả nhận dạng và PTS. FFmpeg dùng một luồng filter cho chế độ này. Trên Linux, detector thử tăng dung lượng pipe RGB lên 1 MiB khi kernel cho phép. Các frame vẫn đi theo thứ tự nguồn.
- Node giữ kết quả đã chuẩn bị và áp dụng từng frame vào đúng hạn theo đồng hồ phát 1×. Frame đã chuẩn bị không mở guard trước PTS. Hạn ngữ cảnh vẫn là PTS kế tiếp cộng một khoảng frame. Tuổi OCR tối đa vẫn là 450 ms cho benchmark. Khi thực sự thiếu frame mới, guard vẫn đóng và thu hồi gợi ý. Hồ sơ giữ riêng `frameReadAtMs`, `framePreparedAtMs`, `detectorReceivedAtMs`, `detectedAtMs` lúc áp dụng theo đồng hồ replay và thời điểm phát.
- Node kiểm tra lại hạn frame ngay trước khi ghi revision hoặc phát. Một mẫu OCR còn hạn có thể chờ rồi được đánh giá bằng frame mới. Ghi nhận OCR một lần. Nếu lần đánh giá tiếp theo bị loại, trace ghi `ocrDecisionDropped`. Các luật nhận dạng, điều kiện đối thủ, roster và xếp cờ giữ nguyên.
- Test đồng hồ đỏ trên mã nền vì không thể giữ frame đã chuẩn bị, sau sửa xác nhận đúng một gợi ý và áp dụng frame combat theo PTS. Ca phát hiện trong review tái hiện log HUD kéo dài qua hạn combat. Sau sửa, không có gợi ý và mẫu chờ bị loại khi frame combat tới. Các test khác chốt biên TTL đúng thời điểm hết hạn, EOF khi vẫn còn frame đang đệm, timeout và mở lại với dữ kiện lặp. [Test điều khiển đồng hồ](../../src/replay/hudPlayback.test.js)

## Kết quả

Runtime đo tại `fbb61fb647b1ef99accef5c29d4ed461ae7c1fb7`. Bảng đếm mỗi lượt độc lập. Độ trễ tính từ PTS frame đầu tiên xác nhận sân mình sau khi đối thủ đã đổi ô tới lúc phát gợi ý. Mỗi ô có giá trị độ trễ tương ứng đúng một gợi ý.

| Bản, lượt | contextTimeout | OCR dự kiến / nhận / bỏ nhịp | Scout revision | Vị trí đúng / lặp / sai / gợi ý sai ngữ cảnh | Trễ phát (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Nền, riêng 1 | 55 | 74 / 74 / 0 | 1 | 1 / 0 / 0 / 0 | 110 |
| Nền, riêng 2 | 2 | 74 / 74 / 0 | 1 | 1 / 0 / 0 / 0 | 112 |
| Nền, riêng 3 | 17 | 74 / 74 / 0 | 1 | 1 / 0 / 0 / 0 | 112 |
| Nền, tải vừa 1 | 205 | 74 / 71 / 3 | 1 | 0 / 0 / 0 / 0 | — |
| Nền, tải vừa 2 | 211 | 74 / 73 / 1 | 1 | 0 / 0 / 0 / 0 | — |
| Nền, tải vừa 3 | 211 | 74 / 72 / 2 | 1 | 0 / 0 / 0 / 0 | — |
| Nền, tải nặng 1 | 213 | 74 / 50 / 24 | 1 | 0 / 0 / 0 / 0 | — |
| Sửa, riêng 1 | 0 | 74 / 74 / 0 | 1 | 1 / 0 / 0 / 0 | 96 |
| Sửa, riêng 2 | 0 | 74 / 74 / 0 | 1 | 1 / 0 / 0 / 0 | 103 |
| Sửa, riêng 3 | 0 | 74 / 74 / 0 | 1 | 1 / 0 / 0 / 0 | 105 |
| Sửa, tải vừa 1 | 0 | 74 / 73 / 1 | 1 | 1 / 0 / 0 / 0 | 253 |
| Sửa, tải vừa 2 | 0 | 74 / 74 / 0 | 1 | 1 / 0 / 0 / 0 | 140 |
| Sửa, tải vừa 3 | 0 | 74 / 74 / 0 | 1 | 1 / 0 / 0 / 0 | 138 |
| Sửa, tải nặng 1 | 135 | 74 / 63 / 11 | 1 | 0 / 0 / 0 / 0 | — |

Độ trễ gộp theo hạng phần trăm làm tròn lên. Mã nền khi chạy riêng có p50/p95 112/112 ms với n = 3. Bản sửa khi chạy riêng có 103/105 ms với n = 3. Bản sửa dưới tải vừa có 140/253 ms với n = 3. Cả ba lượt nền tải vừa không có mẫu gợi ý. Cả sáu lượt nghiệm thu sau sửa qua `score.py smoke --schema`, phát đúng một gợi ý chuyển Galio từ (3,4) sang (3,3), kèm điều kiện gặp đúng đối thủ đã scout. Sáu lượt này áp dụng đủ 444 frame detector mỗi lượt.

Độ trễ áp dụng context ở tải vừa có p95 từng lượt nền 749,333 / 388,667 / 557,667 ms, sau sửa 4,667 / 4 / 6 ms. Mỗi số có 444 frame. Thời gian từ khởi động đến mốc bắt đầu phát 1× ở tải vừa từ 1,39–1,47 giây tại mã nền và 2,97–3,51 giây sau sửa. Sau mốc bắt đầu, đồng hồ nguồn vẫn chạy 1×. Lượt tải vừa sau sửa mất 10,36–10,91 giây tính cả chuẩn bị. Ba lượt tải vừa ở mã nền bị throttle trong 85, 85 và 86 chu kỳ cgroup. Bản sửa ghi 61, 58 và 52. Các phép đo tải chạy tuần tự trong cùng môi trường.

Ở tải nặng, bản sửa ghi 36 lần hết tuổi OCR. Chẳng hạn, mẫu frame 276, PTS `70656`, về lúc 4.714 ms, hết hạn và bị loại ở 5.050 ms. Context tương ứng tới lúc 8.805 ms. Không phát gợi ý xếp cờ hay phát sai ngữ cảnh ở lượt này. Gợi ý roll duy nhất đã phát trước hạn của chính nó. Tổng thời gian lượt nặng sau sửa là 29,22 giây, gồm 10,60 giây khởi động. Đây là ca kiểm tra guard khi bộ đệm cạn.

### Đối chứng VOD thật và hồi quy kinh tế

Un33d qua `score.py real --schema`. Cả hai mốc khớp chủ bàn, tướng và tọa độ, bốn mốc âm giữ trống roster. Tổng 1.800 frame detector, 300/300 mẫu OCR, bỏ nhịp 0. Guard loại 210 mẫu OCR đã trả, gồm 65 lúc scout và 73 khi chuyển sân. Có 0 scout revision, 0 contextTimeout, 0 gợi ý xếp cờ và 0 gợi ý sai ngữ cảnh. Độ trễ ghi nhận hai frame có nhãn là 3 và 4 ms, p50/p95 3/4 ms.

| Ca | Đúng trước / còn hiệu lực / có nhãn | OCR nhận / dự kiến, bỏ nhịp, guard loại | Trễ ảnh tới gợi ý (ms) |
| --- | ---: | --- | --- |
| Mua Varus giá 1 | 1 / 0 / 1 | 100/100, 0, 15 | 73, n = 1 |
| Roll miễn phí | 1 / 1 / 1 | 200/200, 0, 39 | p50/p95 54/73, n = 18 |
| Roll 2 vàng | 1 / 1 / 1 | 100/100, 0, 12 | p50/p95 55/62, n = 4 |
| Mua XP giá 4 | 7 / 1 / 7 | 200/200, 0, 46 | p50/p95 59/64, n = 7 |

Cả bốn ca qua trình chấm với 0 gợi ý cũ sau các giao dịch có nhãn. Ca Varus từ chối ở frame 516 vì tooltip che bench. Ca roll miễn phí và roll 2 vàng thu hồi ở lần xác nhận đổi shop, lần lượt sau mốc giao dịch 18 và 17 ms. Ở ca roll 2 vàng, OCR chụp trước giao dịch tại frame 306, PTS `1889133000`, về ở 5.161 ms sau khi detector đã báo đổi shop. Guard loại mẫu với `shop_version_changed`. Ca XP thu hồi ở cả bảy mốc do `economy_changed`, cách PTS giao dịch từ 0 đến 1 ms.

Node 253/253, Python 63/63 và Rust 10/10. Rust release build đạt. `npm run bench` chạy đủ 200.000 quyết định.

Các lượt dưới tải đo giới hạn của một replay offline có phần chuẩn bị trước khi chạy. Mức tải cao hơn có thể làm cạn phần đệm và khiến dữ kiện hết hạn. Pilot chưa có kiểm định dương đầu cuối trên VOD thật, theo giới hạn nguồn của bàn giao trước. Việc ghi label k3soju và quy ước tọa độ nằm ở nhánh riêng.

## Chạy lại

Media và log lớn ở ngoài Git. Sử dụng đường dẫn scratch dưới đây hoặc đường dẫn tuyệt đối tương đương. Tệp `combined.json`, media và profile dựng được tạo theo [lệnh khôi phục của pilot](set19-scout-positioning.md#chạy-lại). Dùng Python 3.11+, FFmpeg, Tesseract, Node và bản build release của Rust detector.

```bash
root=$PWD
base_sha=124a7a6d380f78bfb9f351fcf7c43780d44ff454
run=/workspace/scratch/tft-scout-load
media=/workspace/scratch/tft-set19-scout
economy=/workspace/scratch/tft-set19-freshness/media
mkdir -p "$run/base" "$run/xp"
cargo build --locked --release --manifest-path rust/shop-change/Cargo.toml
sha256sum "$media/smoke/smoke.mp4" "$media/smoke/board-profile.json"
git archive "$base_sha" | tar -x -C "$run/base"
ln -sfn "$root/rust/shop-change/target" "$run/base/rust/shop-change/target"

for checkout in "$run/base" "$root"; do
  version=after
  if [ "$checkout" = "$run/base" ]; then version=before; fi
  for mode in idle medium heavy; do
    workers=0
    repeats=3
    if [ "$mode" = medium ]; then workers=2; fi
    if [ "$mode" = heavy ]; then workers=5; repeats=1; fi
    python3 docs/validation/set19-scout/replay-load.py --checkout "$checkout" \
      --media "$media" --output "$run/bench-$version-$mode" --workers "$workers" --repeat "$repeats"
  done
done
for mode in idle medium; do
  for trace in "$run"/bench-after-"$mode"/run-*.jsonl; do
    python3 docs/validation/set19-scout/score.py smoke "$trace" --schema
  done
done

python3 docs/validation/set19-scout/verify-source.py "$media"
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js --video "$media/scout.mp4" \
  --profile scripts/hud-campaign/un33d-2946880569-game2-combined-1080p.json \
  --scout-profile scripts/hud-campaign/un33d-2946880569-scout-pilot.json \
  --config "$media/combined.json" --auto-context --combined-pilot --stride 6 \
  --max-age-ms 450 > "$run/real.jsonl"
python3 docs/validation/set19-scout/score.py real "$run/real.jsonl" --schema

OMP_THREAD_LIMIT=1 python3 scripts/benchmark-set19-shop-freshness.py run \
  --media-dir "$economy" --output-dir "$run/economy" buy free paid
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js --video "$economy/free.mp4" \
  --profile scripts/hud-campaign/un33d-2946880569-game2-1080p.json \
  --config src/data/fixtures/set19-live-xp/hud-config.json --planning-clip --xp-pilot \
  --stride 6 --rust-shop-guard > "$run/xp/xp-1.jsonl"
python3 scripts/benchmark-set19-shop-freshness.py summarize \
  --manifest "$media/xp-manifest.json" "$run/xp/xp-1.jsonl"

npm test
npm run bench
TFT_SET18_ART_ZIP="$economy/set18-art.zip" python3 -m unittest discover -s scripts -p 'test*.py'
cargo test --locked --manifest-path rust/shop-change/Cargo.toml
```

Để lặp test xác định trên mã nền, chép riêng tệp test mới vào bản xuất ngoài Git rồi chạy ca theo tên. Lệnh đầu trả mã 1 với lỗi `invalid or early shop detector event`. Lệnh thứ hai đạt.

```bash
cp src/replay/hudPlayback.test.js "$run/base/src/replay/hudPlayback.test.js"
node --test --test-name-pattern='prepared detector frames' "$run/base/src/replay/hudPlayback.test.js"
node --test --test-name-pattern='prepared detector frames' src/replay/hudPlayback.test.js
```
