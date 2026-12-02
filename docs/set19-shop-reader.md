# Đọc shop Set 19 từ VOD

Đường Set 19 đọc tên và giá từ hai vùng riêng trên mỗi ô. ID và bậc dùng danh mục 19.1. Giá lấy từ chữ số trên ảnh. Profile Scarra đặt lại vùng chữ và giá theo khung hình 1080p. `shop_text` chỉ dùng cho OCR. Detector Rust vẫn dùng hình học `shop` để theo dõi thay đổi và trạng thái che shop.

Profile tùy chọn `shop_empty` khai báo năm vùng ảnh và chữ ký 8×8 thang xám của biểu tượng ô trống. Chữ ký Scarra lấy từ ô 1 ở frame 0, vùng pixel `(517, 946, 631, 1048)` sau khi thu nhỏ bằng bộ lọc BOX. Bộ đọc yêu cầu cả độ sáng tương đồng và mẫu tương phản của biểu tượng. Panel tối phẳng, ô mờ hoặc ô bị con trỏ che có thể vẫn là `null`. Kết quả OCR có ID được giữ nguyên. Profile không khai báo chữ ký giữ cách đọc hiện tại.

## Chạy lại trên Scarra

Khôi phục clip Scarra 30:00–30:30 theo [hướng dẫn media](set19-independent-hud-validation.md). SHA-256 phải là `32366a34a50a4cd6563968510ac31f59dfcc06f96f137d3e80534fabff7a420c`. Chạy ở 10 Hz trên nguồn 60 FPS.

```sh
OMP_THREAD_LIMIT=1 python3 scripts/read-set19-vod-hud.py \
  --video "$SCARRA_CLIP" \
  --profile scripts/hud-campaign/scarra-2946515910-1080p.json \
  --stride 6 > scarra-shop-10hz.jsonl
```

Đối chiếu JSONL với `src/data/fixtures/set19-independent-scarra/input.json` tại các frame 900, 1.200 và 1.500 bằng PTS gốc. Một shop đầy đủ cần đúng vị trí từng ô, đúng trạng thái trống và đủ cả ID, bậc và giá cho từng ô có tướng. p95 đo thời gian xử lý ảnh của bộ đọc kể từ khi bắt đầu nhận dạng, tính trên tất cả mẫu trả về.

| Chỉ số | Trước | Sau |
|---|---:|---:|
| ID đúng | 7/13 | 13/13 |
| Bậc đúng | 7/13 | 13/13 |
| Giá đúng | 3/13 | 13/13 |
| Nhận đúng ô trống | 0/2 | 2/2 |
| Ô có tướng bị nhận nhầm là trống | 0/13 | 0/13 |
| Shop đầy đủ | 0/3 | 3/3 |
| Mẫu trả về / mẫu bỏ | 300 / 0 | 300 / 0 |
| p95 nhận dạng | 76,72 ms | 62,27 ms |

Đối chiếu thêm toàn bộ 13 frame có nhãn bằng cách đọc từng ảnh, bao gồm cả frame dùng để căn vùng, cho kết quả 6/7 ô trống và 0/58 ô có tướng bị nhận nhầm thành trống. Ô còn lại ở frame 153 có con trỏ nằm trong vùng ảnh nên giữ `null`. Panel bán quân ở frame 1.744 cũng không tạo ô trống.

Đây là kết quả trên một layout. Webcam Scarra che nút roll. Phần kiểm định gợi ý mua và roll cần media có HUD và bench nhìn rõ.

## Roll 0 vàng từ hình thật

Dùng VOD Un33d 2946880569, hai đoạn HLS gốc từ 1:00:30 đến 1:00:50 ghép với phần khởi tạo MP4. SHA-256 của clip là `fb337f947c1fc988a475f897b92f42a8ec6728355b92a99cdcc05caabe62b3e3`. Profile trận hai căn HP theo vị trí trên bảng xếp hạng của đoạn clip và không dùng cho thời điểm hàng của người chơi di chuyển. Chữ ký ô trống lấy từ Scarra, đặt vào vị trí từng ô ở layout Un33d. Bench còn chỗ được người chạy xác nhận từ hình. Cấu hình minh họa tìm Draven cho tộc Illbeats đang hiện, độ ưu tiên 20, giả định còn 12 bản và 16 tướng cùng bậc. Các giá trị này là tham số thử nghiệm. Fixture nhãn chỉ dùng để đối chiếu sau khi chạy.

```sh
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
  --video "$UN33D_GAME2_CLIP" \
  --profile scripts/hud-campaign/un33d-2946880569-game2-1080p.json \
  --config src/data/fixtures/set19-live-game2/roll-config.json \
  --planning-clip --assume-bench-space --stride 6 --rust-shop-guard \
  > game2-roll-free.jsonl
```

Ở frame 660, OCR đọc 33 HP, 30 vàng, cấp 8, vòng 4-1, giá roll 0 vàng và hai ô shop trống. Replay phát gợi ý roll 0 vàng ở khoảng 11.049 ms theo đồng hồ clip. Giao dịch có nhãn ở frame 666, khoảng 11.100 ms. Rust xác nhận shop đổi ở frame 667, thu hồi gợi ý và loại kết quả OCR từ frame 666 khi kết quả đến sau. Thời điểm phát và thu hồi phụ thuộc lần chạy. Đối chiếu nhãn ở `src/data/fixtures/set19-live-game2/input.json`.

## Mua từ hình thật

Khôi phục đoạn HLS 09:40–09:50 của VOD Un33d bằng cách ghép phần khởi tạo MP4 rồi đến fragment 1080p60. SHA-256 phải là `81f2dd5ae4da82a090e9f05d84313f111efc82c16ff5021be5faa3614ec255ca`.

```sh
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
  --video "$UN33D_BUY_CLIP" \
  --profile scripts/hud-campaign/un33d-2946880569-buy-1080p.json \
  --config src/data/fixtures/set19-live-varus/config.json \
  --planning-clip --stride 6 --rust-shop-guard > game1-buy.jsonl
```

`purchaseMode: "visible_bench"` dùng một ưu tiên cấu hình và yêu cầu một chỗ trống trực tiếp từ cùng khung hình. Vùng `bench_empty` tập trung vào ô bench 4. Chữ ký lấy từ frame 360 theo khung `(715, 724, 830, 849)`, hạ mẫu BOX về 8×8 thang xám. Hàng HP và ô bench trong profile này gắn với camera và vị trí người chơi trong đoạn đã chọn. Tooltip hay quân che vùng mẫu làm bằng chứng ô trống mất hiệu lực. Đầu ra ghi `ownedCopies: "unresolved"` vì đường này chưa kiểm kê đội hình hay suy luận nâng sao. Các quyết định trên replay nhãn đầy đủ vẫn dùng kiểm kê board và bench.

Trong lượt chạy đầu, frame 510 phát gợi ý mua Varus ô 1, giá 1 vàng. Frame 516 thu hồi gợi ý và báo `bench_vacancy_unobserved` vì tooltip. Ô shop trống và vàng giảm ở frame 554. Đối chiếu `src/data/fixtures/set19-live-varus/input.json`. Replay đã thu hồi gợi ý trước giao dịch do mất bằng chứng bench.

## Roll 2 vàng từ hình thật

Dùng đoạn HLS gốc 30:20–30:30 VOD Un33d, có SHA-256 `1c6041d9bb725c67e9de35997e16c70f75cd7c217c931012f867c8518304db6d`. Cấu hình thử tìm Ekko và dùng giả định bench đã kiểm tra từ hình.

```sh
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
  --video "$UN33D_ROLL_CLIP" \
  --profile scripts/hud-campaign/un33d-2946880569-1080p.json \
  --config src/data/fixtures/set19-live-roll/config.json \
  --planning-clip --assume-bench-space --stride 6 --rust-shop-guard \
  > game1-roll-paid.jsonl
```

Đối chiếu giao dịch ở frame 308 theo PTS trong `src/data/fixtures/set19-live-roll/input.json`. Rust xác nhận shop đổi ở frame 309. Mẫu OCR cũ có thể phát trong khoảng từ lúc shop thực sự đổi đến lúc Rust xác nhận. Sau khi nhận sự kiện xác nhận, replay thu hồi gợi ý và loại mẫu thuộc phiên bản shop trước.

## Kiểm định chéo và độ trễ

Trên VOD Un33d độc lập với nguồn Scarra, đối chiếu từng ảnh ở các frame mua 500/553/554, roll 2 vàng 300/308 và roll 0 vàng 665/666. ID, bậc và giá đúng **32/32** ô có tướng cho từng trường. Cả **3/3** ô trống được nhận đúng. Vùng bench mua xác nhận ô 4 ở frame 500, giữ chưa xác định ở frame 553 khi tooltip che và ở frame 554 khi Varus xuất hiện. Giá nút roll đúng ở cả bốn mốc roll. Các profile được căn cho đoạn kiểm thử và cần được xác minh lại khi layout thay đổi.

| Replay 1×, lấy mẫu 10 Hz | Mẫu HUD qua detector | p95 nhận dạng | p95 ảnh đến gợi ý | Gợi ý gần nhất trước giao dịch |
|---|---:|---:|---:|---:|
| Mua Varus, ô 1, 1 vàng | 88 | 60,67 ms | 63 ms | 687 ms |
| Roll 2 vàng | 94 | 68,29 ms | 58 ms | 87 ms |
| Roll 0 vàng | 172 | 66,28 ms | 59 ms | 38 ms |

Trên lượt chạy đối chiếu, lúc roll 2 vàng có một mẫu cũ phát trong 17 ms trước khi Rust xác nhận shop đổi. Sau khi xác nhận, không có mẫu cũ phát lại. Cả ba clip đều có mẫu bị loại do shop đổi hoặc bị che. Lượt Scarra cuối giữ nguyên kết quả 3/3 shop, 300/300 mẫu và có p95 nhận dạng 60,17 ms.
