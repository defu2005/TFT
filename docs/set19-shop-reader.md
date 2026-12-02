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
