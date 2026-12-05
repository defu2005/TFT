# Smoke test capture HUD trên Windows

Bài này cho người có máy Windows đang mở TFT. Script gọi `scripts/hud-reader.py` sẵn có để chụp cửa sổ hiển thị và đọc OCR. Script không sửa reader, không đọc bộ nhớ game, không gửi phím chuột, không cài và không mở client, không dùng tài khoản.

Log mặc định là một dòng JSON. JSON chỉ có phiên bản, trạng thái, độ trễ và số khung. Không có ảnh, không có tên người chơi, không có chữ shop.

## Lệnh

Từ gốc repo, trên Windows PowerShell 5.1 hoặc PowerShell 7:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\test\harness\windows-live\run-tests.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows-live-preflight.ps1 -Mode Fixture
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows-live-preflight.ps1 -Mode Live -Samples 3 -TimeoutSec 20 -SummaryPath "$env:TEMP\tft-windows-live-summary.json"
```

`-Mode Fixture` phát lại `test/harness/windows-live/fixtures/sample-pass.jsonl`. File đó là số liệu tổng hợp, không phải khung hình client. `liveClient` trong log là `NOT_RUN`.

`-Mode Live` mới gọi capture. Cửa sổ TFT phải đang hiện. Script chỉ tìm cửa sổ qua `WindowCapture` của `hud-reader.py`. Nếu thiếu công cụ, bài dừng và ghi lý do. Không có lệnh cài.

`-Samples` từ 1 đến 30, mặc định 1. `-TimeoutSec` từ 1 đến 120, mặc định 20, tính cho từng lần gọi reader. `-Capture` là `window` hoặc `screen`, đúng hai lựa chọn của reader. `screen` vẫn không đưa cửa sổ lên trước.

## Mã thoát

| Mã | `status` | Ý nghĩa |
|---|---|---|
| 0 | `pass` | Fixture hợp lệ, hoặc Live lấy được ít nhất một khung không đen và reader thoát 0 |
| 2 | `blocked` | Live trên Windows nhưng thiếu điều kiện bắt buộc |
| 3 | `fail` | Fixture hỏng, hết giờ, reader lỗi, hoặc mọi khung đen / không có hình |
| 4 | `skip` | Live không áp dụng vì không phải Windows, hoặc Classify đủ điều kiện nhưng không chụp |

`pass` của fixture không phải client thật. `pass` của Live cũng không phải độ chính xác: chưa đối chiếu nhãn tay. `liveClient: SAMPLED` chỉ có khi Live lấy được khung dùng được.

## Blocked và skip

Trên Windows, Live phân loại từng thứ:

| Thiếu | Trạng thái | Vì sao |
|---|---|---|
| Cửa sổ TFT đang hiện | `blocked` | Bài Live cần cửa sổ |
| Python, Pillow, pywin32, Tesseract | `blocked` | Reader không chạy được nếu thiếu |
| FFmpeg hoặc FFprobe | `skip` | Capture cửa sổ không dùng FFmpeg |

Ngoài Windows, cả nhóm trên là `skip` vì capture cửa sổ không chạy ở đó. Fixture luôn ghi các mục này là `skip`.

Khung đen là độ sáng trung bình dưới 8 trên ảnh xám. Ngưỡng này chỉ để phát hiện `PrintWindow` trả ảnh đen. Đổi bằng `-BlackLumaMax`.

Độ trễ dùng nearest rank: sắp mẫu, hạng `ceil(p * n)`. Với hai mẫu 10 và 30, p50 là 10 và p95 là 30.

## Dọn dẹp

Script tạo thư mục `tft-windows-live-*` trong temp, hoặc trong `-WorkRoot`. Khi xong, script dừng tiến trình nó đã mở và xóa thư mục đó. `--output` của reader nằm trong thư mục này, không ghi `captures/`. `cleaned: false` thì bài không được tính `pass`.

Đường dẫn có dấu cách dùng được cho script, fixture và file tóm tắt.

## Việc không chạy ở đây

Runner và máy Linux không có client TFT. Workflow `.github/workflows/windows-live-preflight.yml` chỉ chạy harness và xác nhận Live trên `windows-latest` ra `blocked`, `liveClient` là `NOT_RUN`. Workflow không cài game.

Mẫu ghi chứng cứ lúc chạy client thật: [evidence-template.md](evidence-template.md).
