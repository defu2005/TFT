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

## Bàn giao V2 — 2026-11-29

| Phase | Trạng thái | Kết quả và phạm vi |
|---|---|---|
| 0 | TESTED | Kiểm tra source và endpoint trên hai ref. |
| 1–3 | TESTED cục bộ | Byte thật từ trang tự cấp phát của fixture native. Kiểm kê toàn bộ map của fixture. Kiểm thử định danh lần chạy sai, ánh xạ đổi, frame cụt và vùng ngoài phạm vi. |
| 4–5 | TESTED cục bộ | Deadline, hủy khi đang capture, chụp lặp, bỏ nhịp khi worker trước chưa xong và lưu snapshot sau khi dừng. ADB được mô phỏng trong test điều phối. |
| 6 | TESTED cục bộ | Ghi V2, xác minh SHA-256, mở archive thiếu và đọc fixture archive V1 từ schema tham chiếu. |
| 7–8 | TESTED cục bộ | API, session manifest, giới hạn dung lượng, dashboard, bộ lọc và hex theo trang. Tình trạng và đồng hồ cập nhật trong lúc chạy. Số byte và vùng cập nhật sau khi có snapshot. |
| 9 | BLOCKED trên K40 | Đã kiểm thử local và build ARM64. `adb -d get-state` trả `no devices found` nên chưa đo CPU/RAM trên K40, chưa xác minh USB hoặc shutdown worker native trên K40. |
| 10 | NOT STARTED | Diff chờ kiểm thử V2 trên thiết bị. |

### File thay đổi

- `backend/permission_probe.c` hỗ trợ thêm stream tự chụp. `backend/owned_reader.py` thu stream, đối chiếu định danh và kiểm kê ánh xạ.
- `backend/owned_archive.py` ghi archive nguyên tử và Inspector offline. `backend/owned_jobs.py` quản lý thời gian, job và lưu phiên.
- `backend/mobile_pilot.py` cho phép đặt timeout từng lệnh ADB. `backend/server.py` thêm API capture, tải và Inspector.
- `frontend/index.html`, `frontend/owned.js` và `frontend/style.css` cung cấp biểu mẫu, trạng thái, kiểm tra hash và trình xem hex.
- `backend/test_owned_snapshot.py` kiểm thử 16 trường hợp. [README](../tools/mobile-capture/ram-workbench/README.md) ghi API, định dạng và hướng dẫn build/chạy.

### Kiểm thử và benchmark

| Lệnh hoặc phương pháp | Kết quả |
|---|---|
| `python -B -m unittest discover -s tools/mobile-capture/ram-workbench/backend -p test_owned_snapshot.py` trên Windows | 15 đạt, một test native bỏ qua vì binary Linux. |
| Lệnh tương tự trên Ubuntu 24.04 WSL, với `TFT_TEST_PROBE=/tmp/tft-owned-probe-linux` | 16/16 đạt, gồm kiểm tra byte thực của fixture Linux. |
| GCC native và GCC ARM64 Linux static, `-O2 -Wall -Wextra -Werror` | Hai bản build thành công. CLI cũ của fixture đọc 8.192 byte và báo `EFAULT` với trang `PROT_NONE` trên Linux. |
| Chromium headless qua HTTP loopback với ADB mô phỏng | Chụp một lần, xác minh SHA, chuyển trang hex, link tải, chụp lặp, Dừng và không tràn ngang ở 390 px. |
| Benchmark WSL, 60 lượt chạy worker native rồi ghi và tự kiểm tra archive ZIP ở thư mục tạm | 60/60 khớp. Mỗi lượt kiểm kê 27 mappings, đọc 8.192 byte từ hai vùng, archive 23.073 byte. Trung vị 2,232 ms, P95 3,795 ms. Tổng CPU tiến trình con 47,324 ms, RSS đỉnh tiến trình con do hệ điều hành báo 19.456 KiB. |

Benchmark đo pipeline laptop. Số mappings, độ trễ và tài nguyên thực tế qua USB cần phép đo riêng. Phần `PROT_NONE` được ghi metadata ngoài phạm vi đọc. Dung lượng địa chỉ ánh xạ trong báo cáo là virtual memory. Capture bị ngắt trước khi nhận đầy đủ inventory có cờ `inventory_complete=false` nếu worker đã gửi header. Nếu ngắt trước header thì manifest thiếu định danh và hàng vùng.
