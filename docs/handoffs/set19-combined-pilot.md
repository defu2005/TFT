# Replay chung mua, roll và XP Set 19

`--combined-pilot` chạy ba bộ quyết định trên cùng một luồng OCR và detector. Cấu hình chỉ định `actionOrder` và cấu hình từng hành động. Chọn hành động đầu tiên đủ điều kiện, tối đa một gợi ý mỗi mẫu. Khi cả ba bỏ qua, log ghi lý do riêng trong `actionReasons`. Một cấu hình con có thể là JSON inline hoặc đường dẫn tương đối từ file cấu hình chung.

Thử nghiệm trận hai Un33d dùng thứ tự XP → mua → roll. Mua ưu tiên Galio. Roll theo cấu hình thử tìm Draven. Các tham số này dùng để kiểm chứng đường phát và thu hồi gợi ý. Đường mua và roll chung cần bằng chứng ô trống trên bench. Đường XP dùng ràng buộc XP và vàng riêng. Detector theo dõi thay đổi shop, vùng kinh tế và ô bench đã cấu hình.

## Chạy lại

File 20 giây của Un33d 1:00:30–1:00:50 phải khớp SHA-256 `fb337f947c1fc988a475f897b92f42a8ec6728355b92a99cdcc05caabe62b3e3`. File 70 giây 1:00:30–1:01:40 phải khớp SHA-256 `966e6be248f496032eb5154c4281e0e184d38dc451b1b6d6cd8ea5333f6a980b`. Cả hai bắt đầu ở PTS `3694033000`, time base 1/1.000.000. Các lệnh khôi phục media nằm trong [bàn giao tích hợp](set19-replay-integration.md).

```sh
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
  --video "$UN33D_GAME2_CLIP" \
  --profile scripts/hud-campaign/un33d-2946880569-game2-combined-1080p.json \
  --config src/data/fixtures/set19-live-game2/combined-config.json \
  --combined-pilot --stride 6 > combined.jsonl
```

Cấu hình giới hạn tư vấn vào khoảng PTS `[3702533000, 3705649000)`, tự quan sát sân và đang chuẩn bị ở vòng 4-1. Profile dùng chữ ký ô bench 9 tại frame 612, vùng pixel `(1352, 755, 1412, 847)` theo video 1920×1080. Ngoài khoảng PTS này, replay chỉ ghi HUD và lý do chưa xác nhận khoảng planning. Một mẫu tới trễ sau khi hết khoảng sẽ bị bỏ qua. Thời hạn gợi ý đang hiển thị cũng được giới hạn đến mốc cuối khoảng.

Mốc planning hiện được người kiểm tra chọn từ ảnh. Cấu hình gắn với nguồn clip này và chưa tự nhận diện pha hoặc đổi góc nhìn. Ưu tiên Galio/Draven do người chạy chọn, và một gợi ý mua chỉ xác nhận được quân, giá và ô đang nhìn thấy. Đội hình đang sở hữu và chất lượng chiến thuật vẫn cần chấm riêng.

## Kết quả chạy

Trên nguồn 70 giây, reader trả đủ 700 mẫu. Replay phát 560 bản ghi HUD và loại 140 mẫu qua các bộ kiểm tra độ mới. Có 540 bản ghi báo ngoài khoảng planning đã xác minh. Trong khoảng hợp lệ, replay phát 13 gợi ý XP, 1 gợi ý mua Galio ô 5 giá 3 vàng và 5 gợi ý roll 0 vàng. Đây là số lần phát gợi ý, gồm các lần làm mới cùng hành động. p95 từ PTS ảnh đến gợi ý là 69 ms.

Có 0 gợi ý ngoài khoảng planning và 0 gợi ý cũ tại 7 mốc mua XP và mốc roll 0 vàng có nhãn. Gợi ý mua được đối chiếu với thẻ và giá đang nhìn thấy. Báo cáo chưa chấm xem người chơi thực hiện đúng ô do replay chọn hay chất lượng quyết định khi các lựa chọn cạnh tranh.

Kiểm thử đạt 233 Node, 10 Rust và 37 Python. Năm test Set 18 bỏ qua vì thiếu bộ ảnh. Bốn ca hồi quy Varus, roll trả phí, roll miễn phí và Scarra đều đạt.
