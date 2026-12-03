# Set 19 replay readiness

## Guard và HP

Profile Un33d yêu cầu bốn frame liên tiếp đủ bằng chứng planning và sân tự thân trước khi mở. Khi mất tín hiệu, guard đóng ngay và yêu cầu mẫu OCR mới từ mốc mở lại. Hai frame mở sớm 6425–6426 của baseline được chặn. Trên crop ảnh gốc, guard mở lần đầu ở 6427, chậm thêm hai frame nguồn (~33 ms ở 60 FPS). Profile khác giữ mặc định hai frame trừ khi cấu hình riêng.

Profile HP động tìm hàng bằng chữ ký chân dung tự thân và viền badge. Tesseract chỉ đọc vùng HP của hàng khớp duy nhất. Hàng mơ hồ, mất tín hiệu hoặc chữ số thiếu đồng thuận hoặc lệch khỏi giữa badge trả `null`. Kiểm tra vị trí chặn ca một chữ số còn lộ ở mép. Che khuất vẫn cần thêm ca chấm nếu phần chữ còn lại nằm chính giữa. Profile HP cố định vẫn dùng được. `hpObservation.rankRow` và `hpObservation.reason` giúp kiểm tra vị trí và lý do khi dùng profile động.

Bộ chấm ảnh gốc đạt 18/18 mẫu Un33d về cả HP và số hàng. ROI cố định của baseline chỉ đọc đúng giá trị hoặc null trên 5/18 ảnh. Frame 9624 đang đảo hàng trả null. Chuỗi sau đổi hàng đọc 33 ở hàng 6. Setsuko đạt 10/11 và không nhầm hàng hoặc HP. Mẫu bỏ nằm ở lúc panel kho đồ thay shop. Tập Setsuko cũng được dùng để đối chiếu các lượt chỉnh lại ROI chữ số. Hai frame hiệu chỉnh ngữ cảnh không nằm trong 11 điểm chấm pha. [Nhãn, PTS và checksum](../validation/set19-replay-readiness/README.md)

## Replay 1×

Nguồn chính Un33d 190 giây, stride 6, tối đa 450 ms. Có 64 lần phát gồm 4 XP và 60 roll. Các khoảng planning có nhãn ở 4-1, 4-2 và 4-3 lần lượt có 7, 2 và 15 lần phát. Cả 84 bản ghi HUD đã qua guard ở round 4-3 đều đọc HP 33 tại hàng 6. Có 15 gợi ý roll giá 2 vàng trong khoảng được chấm. Lượt ngắn sau review xác nhận lại 21 roll ở round 4-3 với cùng HP 33 và hàng 6. p50/p95 từ ảnh đến gợi ý là 52/78 ms, so với 53/86 ms ở baseline. Có 0 frame mở sai trong vùng fade đã khóa, 0 gợi ý mới tại khoảng đóng có nhãn và 0 gợi ý dùng ảnh trước mốc mở lại.

k3soju phát 34 gợi ý gồm 12 XP và 22 roll, p50/p95 59,5/108 ms. Có 0 gợi ý mới trong khoảng đóng đã chấm và 0 gợi ý cũ. Setsuko 121,7 giây phát 5 roll với p50/p95 45/55 ms. Hai trên ba điểm planning có nhãn mở guard. Cả tám điểm combat, che khuất và chuyển cảnh được khóa. Đây là bộ chấm theo mốc ảnh rời trên nguồn mới. Các phép đo dùng cùng stride và ngưỡng tuổi mẫu, thời gian xử lý còn phụ thuộc tải Cloud.

Ca mua chạy riêng với chính sách mua ưu tiên trong clip Un33d 30 giây, HLS [3630,3660). Gợi ý Galio ô 3 giá 3 vàng xuất hiện ở PTS 3703633000 và 3703933000. Giá và ô tại 3703633000 đã được đối chiếu ảnh nguồn. Media có SHA-256 `ec0c5c70524a5825260ba34f82248453b76f59fefea5546ec48ddb24da3c58bf`. [Cách tạo config ưu tiên mua](set19-auto-context-replay.md#kiểm-chứng-từng-hành-động-qua-chế-độ-tự-động)

~~~bash
cargo build --locked --release --manifest-path rust/shop-change/Cargo.toml
capture=/workspace/scratch/set19-context-evidence
out="$capture/readiness"
cfg=src/data/fixtures/set19-live-game2/auto-context-config.json
mkdir -p "$out"

run_replay() {
  local name="$1" video="$2" profile="$3" labels="$4"
  OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
    --video "$capture/$video" --profile "scripts/hud-campaign/$profile" \
    --config "$cfg" --combined-pilot --auto-context --stride 6 --max-age-ms 450 \
    > "$out/replay-$name.jsonl"
  python3 docs/validation/set19-auto-context/score.py "$labels" "$out/replay-$name.jsonl"
}
run_replay un33d un33d-long.mp4 un33d-2946880569-game2-combined-1080p.json \
  docs/validation/set19-auto-context/un33d.json
run_replay k3soju k3soju-long.ts k3soju-2947165302-set19-holdout.json \
  docs/validation/set19-auto-context/k3soju.json
run_replay setsuko readiness-setsuko.ts setsuko-2947013412-set19-holdout.json \
  docs/validation/set19-replay-readiness/setsuko-context.json

OMP_THREAD_LIMIT=1 python3 docs/validation/set19-replay-readiness/score-hp.py \
  un33d "$capture" scripts/hud-campaign/un33d-2946880569-game2-combined-1080p.json
OMP_THREAD_LIMIT=1 python3 docs/validation/set19-replay-readiness/score-hp.py \
  setsuko "$capture" scripts/hud-campaign/setsuko-2947013412-set19-holdout.json
~~~

## Capture màn hình X11

`--screen-display` chọn nguồn ảnh X11, dùng cùng reader Python, detector Rust, guard shop/economy/bench và bộ quyết định Node. Một worker ảnh cấp input cho hai luồng OCR và detector. Tối đa một tác vụ OCR đang chạy. Slot quá deadline hoặc capture lỗi đóng ngữ cảnh và buộc lần mở kế tiếp dùng ảnh mới. Mốc cuối phiên đóng trước khi chờ OCR. Một watchdog kết thúc phiên nếu worker treo. Bộ chấm yêu cầu đủ slot theo hình học và clock khai báo, sau đó dùng cả mẫu OCR đã phát lẫn mẫu bị loại để thống kê độ trễ OCR. Hạ tốc độ capture khi độ trễ thu ảnh vượt chu kỳ. Phép đo dùng ffplay trên Xorg dummy 1920×1080 riêng, phát clip 1×. Mốc PTS capture bắt đầu từ 0 với time base của lịch capture. Giữ timestamp đơn điệu của lần thu và thời điểm phát ra để tính độ trễ xử lý.

Lượt 30 Hz dùng chung CPU và bỏ 222/810 slot, chưa phát được gợi ý. Lượt chẩn đoán 20 Hz bỏ 40/440 slot. Có 3 gợi ý roll, p50/p95 capture đến gợi ý 143,89/143,90 ms và một lần thu hồi theo frame sau 18,88 ms. Hai smoke test khi kích thước sai và display không còn sẵn sàng đều ghi đủ 10 trạng thái đóng với 0 gợi ý.

Lượt đo riêng 20 Hz sau review thu được 491/500 frame, 235/250 mẫu OCR nhận được và 223 mẫu OCR bị guard từ chối. Pipeline phát 1 XP và 7 roll. Có 0 gợi ý phát khi context không đủ điều kiện và 0 gợi ý sau mốc kết thúc capture. Có 5 lần thu hồi, trong đó 4 lần có frame nguồn để đo và 1 lần do watchdog detector.

| Đường đo | Số mẫu | p50 / p95 |
| --- | ---: | ---: |
| Yêu cầu chụp → nhận ảnh | 491 | 9,03 / 23,47 ms |
| Nhận ảnh → Node nhận OCR, gồm mẫu bị loại | 235 | 49,03 / 105,12 ms |
| OCR riêng, gồm mẫu bị loại | 235 | 41,59 / 101,13 ms |
| Node nhận OCR → phát gợi ý | 8 | 1 / 2 ms |
| Yêu cầu chụp → phát gợi ý | 8 | 84,39 / 93,89 ms |
| Yêu cầu chụp → thu hồi theo frame | 4 | 18,82 / 24,53 ms |

Chạy từ repo trên display X11 dành cho thử nghiệm. Trong lượt Cloud, Xorg dummy được chỉnh 1920×1080 bằng xrandr. Ví dụ dưới giả thiết display đã khởi động và quyền capture được cấp.

~~~bash
profile=scripts/hud-campaign/un33d-2946880569-game2-combined-1080p.json
display=:93
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
  --screen-display "$display" --screen-width 1920 --screen-height 1080 \
  --screen-fps 20 --screen-seconds 25 --stride 2 --profile "$profile" \
  --config "$cfg" --combined-pilot --auto-context --max-age-ms 450 \
  > "$out/screen-final.jsonl" &
reader=$!
sleep 1
DISPLAY="$display" SDL_VIDEODRIVER=x11 timeout 22s ffplay \
  -threads 2 -filter_threads 1 -ss 6 -autoexit -fs -an -loglevel error \
  /workspace/scratch/set19-un33d-media/roll-free.mp4
wait "$reader"
python3 docs/validation/set19-replay-readiness/score-screen.py "$out/screen-final.jsonl" --stride 2 --fps 20 --seconds 25
~~~

Các số đo bắt đầu tại yêu cầu chụp màn hình trên Cloud. Chúng chưa bao gồm độ trễ render của client TFT, truyền màn hình từ thiết bị khác hoặc độ trễ hiện overlay trên máy chơi.

## Hồi quy

Benchmark Varus, roll 0 vàng, roll 2 vàng và Scarra đều đạt. Hai ca XP có gợi ý đúng trước 7/7 và 11/11 mốc, với 0 gợi ý cũ ở các mốc mua XP đã gắn nhãn. [Benchmark và lệnh chạy](set19-replay-benchmark.md) · [Hai fixture XP](set19-replay-integration.md)

Review toàn nhánh kiểm thêm ca OCR treo với hai luồng cùng process, OCR xong sau EOF, trace thiếu frame và ca che một chữ số HP. Các ca này có test hồi quy sau sửa. Bộ cuối đạt 237 Node, 10 Rust và 52 Python. Năm test Set 18 bỏ qua do thiếu bộ ảnh. Tất cả media và log lớn được lưu dưới `/workspace/scratch/set19-context-evidence/`.

~~~bash
npm test
cargo test --locked --manifest-path rust/shop-change/Cargo.toml
python3 -m unittest discover -s scripts -p 'test*.py'
~~~
