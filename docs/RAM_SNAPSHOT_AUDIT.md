# RAM Snapshot Lab V2

Audit ngày 2026-11-29. Dashboard hiện tại lấy từ `codex/ram` tại `21e35b39`. Nhánh tham chiếu `codex/ram-process-snapshot` tại `c897e89` được kiểm tra qua Git. K40 chưa hiện trong ADB tại thời điểm audit.

## Phase 0 — Kiến trúc và khoảng trống

| Luồng | Hiện tại | Nhánh tham chiếu |
|---|---|---|
| Thiết bị | `GET /api/device` kiểm tra đúng mẫu qua ADB USB, trả vùng pilot | Có thêm luồng chuẩn bị reader cho Android ARM64 |
| Pilot | `POST /api/runs` → `mobile_pilot.py` → `pilot.sh` → ADB pull → báo cáo SHA-256 | Tiếp tục hỗ trợ |
| Mẫu quyền vùng | `POST /api/runs` với `kind=permissions` → `permission_probe.py` → `permission_probe.c` → tự snapshot ba trang → pull và kiểm tra | Giữ cùng cơ chế |
| Danh sách vùng | `GET /api/processes`, `POST /api/process-maps` → `process_maps.py` → Android procfs. UI lọc r/w/x, địa chỉ và pathname không xuất trong response | Có địa chỉ, pathname và định danh PID theo thời điểm bắt đầu |
| Capture process | Dashboard hiện tại chỉ có metadata cho process bên ngoài | `processes.js` → `server.py` → `capture_jobs.py` → `full_process_snapshot.py` → ADB/native `process_snapshot.c` → ZIP `.tftsnap` |
| Tải và xem | `GET /api/runs`, `GET /api/runs/{id}`, `GET /api/runs/{id}/snapshot` | Có archive V1 và CLI `snapshot_inspect.py` để kiểm tra, tìm và đọc offline. CLI hiện bắt buộc manifest V1 |
| Điều khiển máy | `POST /api/phone/connect` → `phone_window.py` → scrcpy | Có cùng mục đích |

Nhánh hiện tại dùng timeout 25 giây trên từng lệnh ADB, giữ khóa trong request POST và dọn staging nếu request lỗi. Chưa có deadline toàn capture, job độc lập, hủy hay session. Nhánh tham chiếu có hủy hợp tác giữa các chunk, giới hạn kích thước và bảo toàn một phần. Một lần ADB pull có thể chờ 120 giây. Chưa có deadline tối đa cấu hình xuyên suốt capture cũng như lịch chụp lặp. V1 gồm `memory.bin`, `manifest.json`, `maps-before.txt` và `maps-after.txt`. Manifest chứa các segment với offset, khoảng thiếu và hash payload.

## Kế hoạch triển khai

1. Tái sử dụng `Pilot`, fixture ARM64 và bộ phân tích metadata. Dùng một luồng snapshot cho tiến trình tự cấp phát vùng thử nghiệm trên K40. So sánh các vùng đủ điều kiện với toàn bộ `/proc/self/maps` của fixture. Phạm vi đọc của luồng V2 là ba vùng được fixture tự cấp phát.
2. Tách worker native, mã giải mã stream, ghi archive và điều phối phiên. Giữ các frame hoàn chỉnh khi deadline, mất kết nối hoặc Cancel. Mô tả rõ byte thiếu. Định dạng V2 version riêng, kiểm tra và đọc ZIP V1 offline.
3. Thêm single deadline và session lặp qua API localhost. Dùng đồng hồ monotonic, một worker mỗi thiết bị được chọn, bỏ qua nhịp nếu worker trước chạy qua nhịp đó.
4. Thêm cấu hình capture và Inspector vào dashboard hiện tại. Kiểm thử pipeline local, sau đó kiểm thử trên K40 khi ADB nhận diện thiết bị. Ưu tiên P0 trước diff engine.

File dự kiến đổi gồm `permission_probe.c`, `server.py`, backend snapshot/job và frontend dashboard. Audit này dùng làm báo cáo tiến độ và tham chiếu kiểm thử.
