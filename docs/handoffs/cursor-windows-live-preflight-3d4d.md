# Bàn giao: smoke test client Windows

- Nhánh: `cursor/windows-live-preflight-3d4d`
- Commit mã: `ab011ea3cec2729c23b6224346511c4f3fafafe3`
- Base: `013450a6d57ad766401660e6999fa92f99cceb42`
- Agent: Cursor Agent
- Ngày: 2026-12-03
- Trạng thái: xong mốc chuẩn bị; client thật chưa chạy

## Mục tiêu

Người có máy Windows và TFT đang mở tự chạy capture/OCR hiện có. Máy không có client phải thấy `blocked` hoặc `skip`, không thấy `pass` của client.

## Đã xong

- `scripts/windows-live-preflight.ps1` gọi `scripts/hud-reader.py` khi `-Mode Live`. Không sửa reader.
- Fixture tổng hợp và harness trong `test/harness/windows-live/`.
- Hướng dẫn và mẫu chứng cứ trong `docs/windows-live/`.
- Workflow mới `.github/workflows/windows-live-preflight.yml`. Không sửa workflow baseline của #22.

## Kết quả đo

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Harness | `ab011ea3cec2729c23b6224346511c4f3fafafe3`, PowerShell 7.4.6, Linux | `pwsh -NoProfile -ExecutionPolicy Bypass -File test/harness/windows-live/run-tests.ps1` | 19 ca, fixture 2 dòng tổng hợp | OK, khoảng 11,5 s, exit 0 | Chưa đối chiếu nhãn tay |
| Live | cùng commit, không phải Windows | `pwsh -NoProfile -ExecutionPolicy Bypass -File scripts/windows-live-preflight.ps1 -Mode Live -TimeoutSec 15 -Samples 1` | 0 | exit 4, `status=skip`, `liveClient=NOT_RUN`, `cleaned=true` | Không gọi capture |
| `hud-reader.py` | blob `296c509750f9ffa12605c89a623b21376a3a66ff` | `git diff --exit-code -- scripts/hud-reader.py scripts/hud_ocr.py scripts/hud_tesseract.py` |  | exit 0 | File reader không đổi |

Client TFT thật: **NOT RUN**. Không có máy Windows với game đang mở.

## Đang chạy

Không có tiến trình preflight còn sống. Thư mục tạm của harness đã xóa. Không tạo `captures/`.

## Chưa xong / bị chặn

- Run [47234862665](https://github.com/defu2005/TFT/actions/runs/47234862665), job `144711147659`: 19 ca fixture đạt trên PowerShell 5.1 và 7. Bước Live in `status=blocked exit=2 liveClient=NOT_RUN client=skip ffmpeg=skip tesseract=blocked pywin32=blocked` rồi step thoát 1, không có câu assert. Wrapper `powershell -command ". '{0}'"` nối `exit $LASTEXITCODE`, nên exit 2 của công cụ làm step đỏ. Sửa hẹp: sau assert và `Remove-Item`, gán `$global:LASTEXITCODE = 0` rồi `exit 0`. Assert `throw` vẫn làm step đỏ. Không dùng `continue-on-error`.
- Lần chạy client thật cần người có TFT đang hiện. Mẫu ghi ở `docs/windows-live/evidence-template.md`. Client thật vẫn NOT RUN.

## Yêu cầu dữ liệu

- Không gửi yêu cầu mới.
- Không cần ảnh HUD hay tài khoản.

## Quyết định đã chốt

- Thiếu client, Python, Pillow, pywin32 hoặc Tesseract trên Windows là `blocked` (exit 2).
- Thiếu FFmpeg/FFprobe khi chụp cửa sổ là `skip`. Ngoài Windows, Live là `skip` (exit 4).
- Fixture hợp lệ exit 0 nhưng `liveClient` vẫn `NOT_RUN`.
- Log mặc định không có ảnh, chữ shop, hay tên tài khoản.
- Không đọc bộ nhớ, không gửi input, không cài hoặc mở client.

## Rủi ro và giả định

- `pass` của Live chỉ nghĩa là có khung không đen và reader thoát 0. Chưa đối chiếu nhãn tay.
- Ngưỡng khung đen là độ sáng trung bình dưới 8. Đây là ngưỡng smoke, không phải đo hiển thị.
- PowerShell 5.1 đã chạy 19 ca trên run 47234862665. Bước Live của run đó đỏ vì wrapper, không phải vì assert. Run sau commit sửa workflow là bản cần xanh.

## Cách tiếp tục

1. Xem workflow `windows-live-preflight` trên head của nhánh.
2. Trên máy có TFT đang hiện: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows-live-preflight.ps1 -Mode Live -Samples 3 -TimeoutSec 20 -SummaryPath "$env:TEMP\tft-windows-live-summary.json"`
3. Điền `docs/windows-live/evidence-template.md` tại máy đó. Không commit JSON hoặc ảnh.
