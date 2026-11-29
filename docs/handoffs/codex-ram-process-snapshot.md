# Bàn giao: snapshot vùng RAM của process Android

- Nhánh: `codex/ram-process-snapshot`.
- Ngày: 2026-11-29.
- Trạng thái: xong phần triển khai và kiểm thử offline; chờ phép thử thiết bị.
- Phụ thuộc: bản Android RAM Snapshot Lab trên `codex/ram`, commit `21e35b39d07d31fb14f6a6e29b4bd3bc79f48f3d`. Đây là bản người dùng vừa giao tiếp tục; nó chưa có trên `master` tại thời điểm triển khai.

## Mục tiêu và phần đã xong

Chọn process và mapping trong Lab rồi chụp byte thật của vùng đó, thay vì dùng lựa chọn process chỉ để xem metadata.

- Thêm reader C `process_snapshot.c`, adapter Python và API `kind: process`.
- Địa chỉ giữ dạng hex/BigInt; mỗi lượt giới hạn 64 MiB trong một mapping, offset không cần căn trang.
- Reader dùng `process_vm_readv` theo các trang, giới hạn vòng đọc 15 giây, lưu bytes thành công nối tiếp và mô tả mọi đoạn thiếu bằng `segments`.
- Đối chiếu PID, tên, `start_time_ticks` và mapping trước/sau. Khi phát hiện thay đổi, giữ bằng chứng nhưng đánh dấu thất bại.
- Lựa chọn root là boolean tường minh. Context ghim serial và trả ADB về shell nếu chính lượt đó đã chuyển từ shell sang root.
- UI có form chụp vùng đã chọn, báo cáo complete/partial/failed, lý do lỗi, hash truyền tệp, tải JSON/binary và mở lại lịch sử.
- API chỉ publish sau khi hoàn tất ghi báo cáo; lịch sử không liệt kê staging. Tải binary theo luồng và trả khóa thiết bị trước khi gửi phản hồi hoàn tất.

## Kiểm chứng đã chạy

| Phép kiểm tra | Dữ liệu/môi trường | Kết quả |
| --- | --- | --- |
| `python3 -B -m unittest discover -s tools/mobile-capture/ram-workbench/backend -p 'test_*.py'` | Linux; ADB giả lập, process fixture, C syscall giả lập và phép thử kernel từ chối thật | 44 test: 42 đạt, 2 bỏ qua có điều kiện |
| C compiler trong bộ test | `cc -std=c11 -O2 -Wall -Wextra -Werror` | Biên dịch đạt |
| `node --check` cho `frontend/app.js` và `frontend/processes.js`; `sh -n` cho `backend/pilot.sh` | Phân tích cú pháp | Đạt |
| Smoke JSDOM qua HTTP server thật | Thiết bị/reader giả lập, gồm địa chỉ lớn hơn 2^53, partial, EPERM, PID đổi, history, tải bytes, giới hạn64 MiB | 10 luồng đạt; 0 lỗi JavaScript/API ngoài dự kiến |
| `git diff --check` | Diff của tính năng | Đạt |

Hai test native positive bị bỏ qua vì phép thử độc lập `process_vm_readv` đọc chính buffer của tiến trình cũng trả `EPERM` trên host này. Giữ nguyên các test để chạy trên môi trường cho phép; không đổi quyền hoặc dùng đường đọc khác để vượt hạn chế. Các đường success/partial được kiểm tra bằng syscall giả lập và phải được ghi rõ là giả lập.

Không thực hiện phép thử Android/K40. Chromium trong môi trường thiếu binary và tải bổ sung bị HTTP 403; smoke giao diện là DOM + HTTP, chưa phải đo hiển thị trình duyệt.

## Quyết định và giới hạn

- File nhị phân chứa các bytes đọc thành công nối tiếp; vùng thiếu không được chèn số 0. Dùng `segments[].file_offset` để ánh xạ về địa chỉ RAM.
- `verified_file` chỉ mô tả độ toàn vẹn của file truyền từ thiết bị. `status`, `identity_verified` và `mapping_verified` phải được đọc riêng.
- Không dừng process: snapshot có `non_atomic: true`. Chưa giải mã dữ liệu thành game state của Coach.
- Helper ARM64 cần build riêng theo README; binary và bằng chứng runtime không được commit.
- Không có tiến trình ADB, root/unroot hay chụp điện thoại đang chạy từ phiên triển khai này.

## Tiếp tục trên thiết bị

1. Đọc `tools/mobile-capture/ram-workbench/README.md`, build `process-snapshot-arm64` hoặc truyền `--process-snapshot` cho server.
2. Chạy server, chọn process/mapping và một vùng nhỏ; chụp bằng quyền hiện tại, lưu báo cáo byte thực và lỗi nếu có.
3. Nếu dùng Rooted debugging đã bật trên thiết bị, kiểm tra UID được khôi phục sau cả thành công lẫn lỗi.
4. Đối chiếu file tải về với report và thử chọn lại sau khi process khởi động lại. Chỉ ghi kết quả đọc TFT thành công sau phép đo này.

## Yêu cầu dữ liệu

Chưa tạo request liên workstream. Phép thử thiết bị cần máy có K40 và quyền ADB thích hợp; không dùng dữ liệu game thật trong bộ test đã commit.
