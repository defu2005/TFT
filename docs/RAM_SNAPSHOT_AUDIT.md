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
| 9 | TESTED trên K40 | Ngày 2026-11-30, kiểm thử ARM64 qua ADB ở UID 2000, với phiên chụp một lần, hết giờ, chụp lặp, dừng và đối chiếu archive. |
| 10 | TESTED với archive K40 | Diff V2 ghép vùng theo định danh ổn định, tách byte chưa đối chiếu và xuất JSON. |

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

### Kiểm thử K40 — 2026-11-30

ADB nhận `ares`, shell UID 2000. Lần đầu ADB Windows trả frame có đuôi CRLF. Parser đã được sửa để nhận cả LF và CRLF, với test hồi quy riêng. Bản chạy từ dashboard cổng `8766` cho kết quả:

| Thử nghiệm | Kết quả |
|---|---|
| Capture đơn | 13 ánh xạ, 2 vùng đủ điều kiện, đọc 8.192 byte. `PROT_NONE` có metadata và không thu byte. Hash từng thành phần khớp khi tải ZIP xuống và đọc lại. |
| Deadline 10 ms | Kết thúc với `timeout` trước khi nhận header. Archive chưa đầy đủ có 0 byte, mở được và hash khớp. |
| Chụp lặp 5 giây, nhịp 0,5 giây | 10/10 capture đầy đủ, không bỏ nhịp. Kiểm tra byte fixture và hash cả 10 archive. Tổng payload 81.920 byte, tổng ZIP 167.816 byte. Trung vị 79,17 ms, cao nhất 112,48 ms theo đồng hồ backend, gồm ADB nhận stream và giải mã. |
| Dừng phiên | Trả `CANCELLED`, giữ snapshot đã ghi. `ps` và danh sách `/data/local/tmp` xác nhận worker và executable tạm đã được dọn. ADB vẫn UID 2000. |
| Tài nguyên native | Một lượt đo bằng `adb shell toybox time -v` với stream chuyển tới `/dev/null`. CPU 2,331 ms, RSS đỉnh 3.936 KiB, thời gian thực 2,622 ms. |
| Diff API, offline và giao diện | Hai snapshot có địa chỉ khác nhau nhưng ghép đúng hai bộ đệm. Đối chiếu đủ 8.192 byte và phát hiện 8.192 byte đổi theo giá trị fixture. Khi so với archive timeout, đối chiếu 0 byte và báo 8.192 byte chưa biết. JSON tải về khớp API. Chromium hiển thị Diff Viewer với archive thật ở chiều rộng 390 px. |

Sau bổ sung CRLF và diff, bộ test có 19/19 đạt trên WSL, Windows có 18 đạt và một test native Linux bỏ qua. Log, archive và bằng chứng benchmark lưu ngoài Git dưới `%LOCALAPPDATA%/tft-capture-evidence/`.

### Kiểm thử tiến độ, ngắt kết nối và phục hồi

Fixture ARM64 kiểm thử dùng cùng mã nguồn với bản bình thường và thêm 180 ms sau mỗi frame. Nhịp này cho phép quan sát và dừng worker trong lúc truyền thật qua USB trên K40.

| Thử nghiệm | Kết quả |
|---|---|
| Chọn thiết bị và tiến trình | API nhận diện được K40, chấp nhận đúng transport đang kết nối. Test danh sách giả lập hai thiết bị USB xác nhận backend giữ cả hai mục và loại ADB mạng, emulator hoặc thiết bị chưa cấp quyền. |
| Tiến độ và hủy giữa lần chụp | API trả 13 vùng, 1.024 byte đã đọc và 7.168 byte còn lại trước khi hủy. Archive `cancelled` giữ đúng 1.024 byte, khai báo 7.168 byte thiếu và qua kiểm tra SHA-256. |
| Dashboard với K40 | Chromium chọn thiết bị và fixture, hiển thị dữ liệu đang truyền, hủy và mở lại archive dở cùng SHA-256. |
| Hết giờ khi đang truyền | Với giới hạn 420 ms, archive giữ 3.072 byte và ghi thiếu 5.120 byte. Kiểm tra SHA-256 đạt. |
| Ngắt ADB thật | Làm ngắt transport qua `adb -t <transport> reconnect` giữa lần chụp. Archive giữ 1.024 byte, ghi thiếu 7.168 byte và báo `read_failed`. ADB chưa tự thấy thiết bị ngay sau thao tác. |
| Kết nối lại | Khởi động lại ADB trên laptop với danh sách transport rỗng. K40 nhận lại mà không rút cáp. Lần chụp tiếp theo đủ 8.192 byte. Kiểm tra thư mục tạm trên K40 không còn executable của các lần thử. |
| Lỗi ghi theo giới hạn hệ điều hành | Chạy worker native Linux và giới hạn tệp của backend 4 KiB bằng `RLIMIT_FSIZE`. Ghi ZIP thất bại, trả `storage_limit`, ghi được session manifest lỗi và dọn ZIP dở. Ngưỡng dung lượng trống cũng có test tự động. |

Đã kiểm tra bảo toàn các frame hợp lệ nếu frame kế tiếp có dữ liệu sai hoặc lệch offset. Trạng thái `permission_denied` ở từng vùng đủ điều kiện và trường hợp tiếp tục đọc vùng sau khi một vùng gặp lỗi riêng vẫn cần kiểm thử với reader native. Bộ chọn hai thiết bị được kiểm thử bằng dữ liệu ADB mô phỏng, do lần thử phần cứng chỉ có một K40.
