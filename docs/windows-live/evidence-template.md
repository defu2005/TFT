# Chứng cứ smoke client TFT

Điền sau một lần `-Mode Live` trên máy đang mở TFT. Không dán ảnh, không dán log HUD thô, không ghi Riot ID, tên tài khoản, hoặc đường dẫn trong hồ sơ người dùng.

Nếu chưa chạy trên client thật, ghi `NOT RUN` ở dòng đầu và để trống các số đo.

## Lần chạy

- Client thật: NOT RUN
- Ngày:
- Base SHA:
- Head SHA:
- `hudReaderBlob`:
- OS (chỉ phiên bản, không tên máy):
- PowerShell:
- Python / Tesseract / FFmpeg (chuỗi version trong JSON, hoặc `null`):

## Lệnh

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows-live-preflight.ps1 -Mode Live -Samples 3 -TimeoutSec 20 -SummaryPath "$env:TEMP\tft-windows-live-summary.json"
```

- Mã thoát:
- `status`:
- `liveClient`:
- `samples`:

## Công cụ

| Mục | status | Ghi chú ngắn |
|---|---|---|
| client | | |
| python | | |
| pillow | | |
| pywin32 | | |
| tesseract | | |
| ffmpeg | | |
| ffprobe | | |
| capture | | |

## Số đo

Các số lấy từ `latencyMs` và `frames` của JSON tóm tắt. Chưa đối chiếu nhãn tay, không gọi là độ chính xác.

| Metric | n | min | p50 | p95 | max |
|---|---|---|---|---|---|
| capture | | | | | |
| recognition | | | | | |
| endToEnd | | | | | |

| Khung | Số |
|---|---|
| total | |
| black | |
| unavailable | |
| hudDetected | |

- `timedOut`:
- `cleaned`:

## Kết luận

Một câu: pipeline có trả mẫu dùng được hay bị `blocked` / `fail`. Giữ file JSON trên máy. Không commit JSON, ảnh, hoặc log riêng.
