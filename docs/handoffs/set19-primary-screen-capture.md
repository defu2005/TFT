# Capture màn hình chính cho Set 19

`--screen-primary` chọn ảnh màn hình chính do Pillow trả về. Trên Windows, Node gọi `python` và detector dùng `shop-change.exe`; trên Linux, Node gọi `python3`. Chế độ `--screen-display :N` tiếp tục chọn display X11 cụ thể. Mỗi lệnh chọn một nguồn.

Python chuyển bản ghi OCR và detector qua stdout có trường kênh, với một khóa ghi JSONL cho hai luồng. Node phân kênh trước khi đưa về parser và guard hiện có. Hai luồng dùng chung mốc bắt đầu. Kích thước ảnh sai, mất capture và mốc kết thúc vẫn đóng guard. Output replay và phần hiển thị gợi ý tiếp tục dùng các bản ghi đã có. `playbackStart.screenGeometry.captureMode` ghi `primary` hoặc `x11-display`.

## Kiểm thử Cloud

Hai lượt phát clip 1× qua màn hình ảo Linux chạy 15 Hz và 12 giây. Chế độ màn hình chính thu 176/180 slot, OCR nhận 85 mẫu và phát 3 gợi ý roll. Chế độ X11 chỉ định thu 178/180 slot, OCR nhận 89 mẫu và phát 2 gợi ý roll. Hai lượt có 0 gợi ý trong ngữ cảnh không hợp lệ và 0 sau mốc kết thúc. Khi cấu hình 1280×720 trên display thực 1920×1080, cả 10 slot đều đóng vì sai kích thước và không phát gợi ý. Các số liệu xác nhận đường truyền tới guard trên Linux. Capture trong trận trên Windows vẫn cần chạy lại tại máy chơi.

## Chạy thử trên máy Windows

Chạy từ gốc repo với Node, Rust, Python có Pillow và Tesseract tiếng Anh trên PATH. Chọn profile khớp nội dung thực trên màn hình chính. Profile ví dụ đã hiệu chỉnh trên nguồn Un33d 1080p. Kiểm kích thước trước khi bắt đầu.

```powershell
Get-Command node, cargo, python, tesseract
python -c "from PIL import ImageGrab; print(ImageGrab.grab().size)"
cargo build --locked --release --manifest-path rust/shop-change/Cargo.toml
```

Ví dụ dưới dùng PowerShell 7 để giữ JSONL UTF-8 khi lưu trace. Để TFT hoặc nguồn ảnh cần thử ở màn hình chính. Phần terminal nên nằm ngoài vùng HUD.

```powershell
$profile = "scripts/hud-campaign/un33d-2946880569-game2-combined-1080p.json"
$config = "src/data/fixtures/set19-live-game2/auto-context-config.json"
node scripts/replay-set19-hud.js --screen-primary --screen-width 1920 --screen-height 1080 --screen-fps 15 --screen-seconds 25 --stride 2 --max-age-ms 450 --profile $profile --config $config --combined-pilot --auto-context |
  Tee-Object -FilePath screen-primary.jsonl |
  node scripts/show-set19-suggestions.js --live-clock --timings terminal-primary.jsonl
python docs/validation/set19-replay-readiness/score-screen.py screen-primary.jsonl --stride 2 --fps 15 --seconds 25 --terminal-timings terminal-primary.jsonl
```

Để nghiệm thu trên máy chơi, chạy lần lượt ca mua, roll và XP có ghi mốc màn hình. Kiểm gợi ý đang hiện trước thao tác và biến mất khi bằng chứng không còn hợp lệ. Báo số slot bỏ, số gợi ý, lý do từ chối và độ trễ theo từng nhóm. Chọn tên log terminal mới ở mỗi lượt. Số đo terminal kết thúc ở lần ghi stdout, còn thời gian render trên màn hình cần phép đo riêng. [Bộ chấm và số đo capture Cloud](set19-realtime-backlog.md)
