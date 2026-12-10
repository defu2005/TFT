# Thử nghiệm runner TFT Mobile

Hai bản thử chạy độc lập. App Android đo tốc độ nhận ảnh trên thiết bị. Probe Python chạy checkpoint Windows với ảnh và thao tác ADB từ PC. Mục tiêu tiếp theo là đưa vòng xử lý vào app Android và kiểm chứng qua nhiều pha của trận.

## Thu ảnh trên Android

Mã nguồn trong `android/` dùng Java 17 và Android API 34. Có thể đưa manifest và hai lớp vào một dự án Android trống với namespace `dev.tftcoach.mobileprobe`, SDK biên dịch từ 34, SDK tối thiểu 34 và target 34. Build APK debug và cài vào điện thoại thử qua ADB.

Mở TFT trước, mở TFT Mobile Probe và bắt đầu đo. Xác nhận hộp thoại chia sẻ màn hình và quay về TFT. App thu ảnh trong 25 giây, đọc một pixel ở các mốc đo và ghi số liệu vào `logcat`. App chỉ ghi số liệu, không lưu ảnh.

```powershell
adb -s <serial> logcat -d -s TftMobileProbe:I
```

## Thử quyết định và biên nhận qua ADB

Chạy từ gốc repo trên Windows với ADB, Python có NumPy và Pillow, và WSL Ubuntu-24.04 có Python, Pillow và Tesseract tiếng Anh. Probe kiểm tra SHA-256 của checkpoint Live trong `%LOCALAPPDATA%/tft-coach/hud-shared-v1/hud-student-aggregated.npz`.

Profile hiện dùng Redmi K40G 2400 × 1080 trong pha chuẩn bị 1-1 của Thử Thách Của Gà Máy. Mở shop và xác nhận chỉ có một quân trên bàn. Probe mặc định chỉ đọc và trả quyết định. Chỉ thêm `--dispatch-pve` sau khi kiểm tra đúng bàn thử solo và muốn gửi tối đa ba lượt mua. Mỗi lượt so ảnh mới trước khi chạm, sau đó đối chiếu vàng, ô shop và bench. Những pha khác cần hiệu chuẩn và kiểm thử riêng.

```powershell
python tools/mobile-probe/host/probe.py <adb.exe> <output-dir> --serial <serial>
```

Đặt thư mục output ngoài repo. Mỗi lần chạy dùng thư mục riêng để giữ ảnh và `events.jsonl`.

[Bàn giao và số đo](../../docs/handoffs/orchestrator-latest.md#cập-nhật-2026-12-10--tft-mobile) · [Nhật ký kỹ thuật](../../docs/technical-decisions.md#2026-12-10--thử-thu-ảnh-ngay-trên-android)
