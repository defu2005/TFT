# RAM Snapshot Lab

Công cụ cục bộ cho bộ đệm tổng hợp do pilot tự cấp phát trên Android. Backend chạy `awk` qua USB ADB, lấy danh sách vùng do pilot công bố và đối chiếu snapshot trên laptop.

## Chạy

Từ thư mục gốc của repo, dùng Python 3.11 trở lên.

```powershell
python -B tools/mobile-capture/ram-workbench/backend/server.py
```

Mở <http://127.0.0.1:8765/>. Kết nối một K40 Gaming (`ares`) qua USB đã cấp quyền gỡ lỗi. Dùng `--adb` nếu ADB ở vị trí khác, `--model` để đặt mã thiết bị Android, hoặc `--port` nếu cổng mặc định đang dùng. Snapshot và báo cáo mặc định nằm trong `%LOCALAPPDATA%/tft-capture-evidence/ram-workbench`. Có thể truyền `--output` tới một thư mục ngoài repo.

## Chọn và kiểm tra vùng

- **Mã mẫu** gồm 8 byte đầu. **Dữ liệu tổng hợp** bắt đầu ở byte 8. **Toàn bộ bộ đệm** dài 65.536 byte.
- **Vùng tùy chỉnh** dùng offset tính từ đầu đệm và độ dài tính bằng byte. Ví dụ offset 4096, độ dài 1024 lưu 1 KiB từ mỗi mẫu.
- Mỗi lần chạy ghi tuần tự từ 1 đến 120 mẫu. Kết quả gồm thời gian tạo và ghi toàn lô, thời gian kéo ADB, số mẫu khớp và SHA-256. Bảng hiển thị tối đa 32 byte đầu mỗi mẫu.
- Lịch sử hiển thị 30 lượt gần nhất. Mỗi lượt có thể tải báo cáo JSON và snapshot nhị phân gồm các mẫu nối tiếp nhau.

## Mã nguồn

`backend/pilot.sh` chạy trên Android. `backend/mobile_pilot.py` điều phối ADB và xác minh dữ liệu. `backend/server.py` phục vụ giao diện và API cục bộ. `frontend/` chứa HTML, CSS và JavaScript. Bộ snapshot tổng hợp trên laptop nằm trong `backend/memory_lab.py` và có thể gọi qua đường dẫn CLI cũ `tools/mobile-capture/memory_lab.py`.

## Vùng nhớ theo process

Chọn TFT hoặc tìm process theo tên/PID, rồi bấm **Xem vùng nhớ**. Có thể kết hợp các bộ lọc đọc, ghi và thực thi. Chọn số thứ tự trong bảng để xem kích thước, loại ánh xạ và cờ truy cập của vùng đó. Các cờ mô tả quyền của process trên vùng nhớ.

Endpoint trả metadata được rút gọn từ `/proc/<pid>/maps`. Khi quyền shell bị từ chối, backend dùng Rooted debugging đã bật sẵn để đọc bản đồ rồi trả ADB về UID ban đầu. Chuyển quyền ADB có thể làm scrcpy ngắt. Snapshot nhị phân nằm ở phần pilot tổng hợp.

## Snapshot theo quyền vùng nhớ

Trên K40, tiến trình mẫu ARM64 cấp phát ba trang cùng lúc, ghi fixture riêng vào từng trang và đặt quyền bằng `mprotect`. Nó ghi từng trang vào snapshot bằng `write` từ chính tiến trình mẫu. Báo cáo giữ số byte thực tế và lỗi của từng vùng. Bản tải xuống chứa các byte đọc được theo thứ tự bảng.

Để build lại trên Windows có WSL và `aarch64-linux-gnu-gcc`, chạy từ gốc repo:

```powershell
$out = "$env:LOCALAPPDATA/tft-capture-evidence/ram-workbench-tools"
New-Item -ItemType Directory -Force $out | Out-Null
$source = (Resolve-Path tools/mobile-capture/ram-workbench/backend/permission_probe.c).Path.Replace('\', '/')
$sourceWsl = (wsl -- wslpath -a $source).Trim()
$binaryWsl = (wsl -- wslpath -a "$out/permission-probe-arm64").Trim()
wsl -- aarch64-linux-gnu-gcc -static -O2 -Wall -Wextra -Werror $sourceWsl -o $binaryWsl
```

Máy chạy server có thể chỉ định một binary đã build bằng `--permission-probe`. Trong Lab, bấm **Chạy tiến trình mẫu**. Kết quả xuất hiện ngay trong phần **Snapshot theo quyền vùng nhớ** và được lưu vào lịch sử.

So sánh shell và root dựa trên UID trong khối kết quả hoặc lịch sử. Hai lượt dùng cùng tiến trình mẫu và cùng đường ghi snapshot. Khi Lab được gọi qua ADB đang chạy dưới quyền root, báo cáo ghi UID 0. Trình duyệt dùng nút chạy mẫu với quyền hiện tại của ADB.

## Điều khiển K40 từ laptop

Bấm **Kết nối điện thoại** để mở cửa sổ scrcpy **K40-Home** trên màn hình Windows. Bấm chuột trái để chạm, kéo để vuốt và gõ trong ô nhập bằng bàn phím laptop. Nút tái sử dụng cửa sổ do phiên server hiện tại đã mở. Với K40 tháo màn, Lab dùng cấu hình đã kiểm chứng gồm tắt đầu ra panel, hiển thị phần mềm và giới hạn luồng ở 1.280 pixel theo cạnh dài.

Lab tìm scrcpy trong bộ portable đã cài hoặc trong PATH. Có thể chỉ định executable bằng `--scrcpy`. Nhật ký scrcpy nằm cạnh các báo cáo trong thư mục dữ liệu cục bộ.

## Kết quả kiểm chứng trên K40

| Phép thử | Kết quả |
| --- | --- |
| Toàn bộ bộ đệm pilot và vùng tùy chỉnh | Hai lượt 60/60 mẫu khớp, SHA-256 đúng |
| Ba vùng do tiến trình mẫu tự cấp phát, quyền shell và root | Cả hai lượt đọc 8.192/12.288 byte. Vùng PROT_NONE thiếu 4.096 byte với EFAULT. Hai file có cùng SHA-256 |
| Metadata vùng nhớ | Đã trả ánh xạ TFT, surfaceflinger và init. ADB tự về UID 2000 sau lượt cần root |
| Kết nối điện thoại | Endpoint mở cửa sổ scrcpy có hình. Yêu cầu lặp dùng lại tiến trình. Yêu cầu không có Origin cục bộ bị từ chối |
