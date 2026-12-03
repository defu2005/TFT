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

Để TFT ở màn hình chính và đặt cửa sổ terminal ngoài vùng HUD đang đo, chẳng hạn trên màn hình phụ. Lệnh chạy dùng trực tiếp Node, có thể gọi từ PowerShell. Chọn tên thư mục kết quả mới ở mỗi lượt.

```powershell
$profile = "scripts/hud-campaign/un33d-2946880569-game2-combined-1080p.json"
$config = "src/data/fixtures/set19-live-game2/auto-context-config.json"
node scripts/run-set19-screen-pilot.js --output "screen-primary-01" --profile $profile --config $config
```

Mặc định chạy 25 giây ở 1920×1080 và 15 Hz. Có thể đổi bằng `--seconds`, `--width`, `--height`, `--fps` và `--stride`. Chọn hình học khớp profile đã căn. Lệnh dùng cùng luồng OCR, detector, guard và terminal như hai CLI hiện có. Trong thư mục đầu ra:

- `capture.jsonl` giữ trace đầy đủ gồm gợi ý và lý do thu hồi.
- `terminal.jsonl` giữ dấu thời gian callback ghi thẻ.
- `score.json` nối hai log và tính thời gian theo từng tầng, số slot hụt và gợi ý ngoài ngữ cảnh.
- `session.json` ghi đối số, nền tảng, hash profile/config và tình trạng phiên.
- `capture.stderr.log` giữ lỗi capture nếu phiên lỗi.

Để nghiệm thu trên máy chơi, chạy lần lượt ca mua, roll và XP có ghi mốc trên màn hình. Kiểm gợi ý đang hiện trước thao tác và biến mất khi bằng chứng không còn hợp lệ. Đối chiếu thao tác thực tế với trace. Trạng thái `scored` xác nhận trace đủ cấu trúc để tính điểm. Số đo terminal kết thúc ở callback ghi stdout.

## Kiểm tra lệnh đóng gói

Chạy clip roll đã lưu qua Xorg dummy 1920×1080, bắt đầu phát ở giây 6. Lệnh mới chạy 12 giây, 15 Hz, OCR stride 2. Kết quả thu 162/180 slot, phát 3 gợi ý roll và có đủ 3 xác nhận ghi thẻ. p50/p95 từ bắt đầu chụp đến ghi xong thẻ là 91,87/95,56 ms. Có 3 lần thu hồi và 0 gợi ý ở ngữ cảnh không hợp lệ hoặc sau khi capture đóng. Lượt này dùng Linux và clip phát lại. Phép nghiệm thu trong client Windows vẫn cần trace từ máy chơi.
