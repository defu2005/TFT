# Bàn giao import bộ nhớ ngoài cho RAM Snapshot Lab

Ngày 2026-11-30. Nhánh **codex/ram-snapshot-import**, dựa trên **bbe47041**. Các mốc so sánh gồm **98614281** của mobile fixture telemetry và **0286a5b9** của RAM app profiler.

## Đánh giá upstream

| Nguồn | Cơ chế và kết quả |
| --- | --- |
| [pmdump tại cb124e46](https://github.com/friendlyJLee/pmdump/tree/cb124e46de24d8969aa3744b8297f355055ec770) | Cây gồm một file C, parser Python 2, hai Makefile và bốn binary. Header C ghi GPL-2.0-or-later. Công cụ đọc bản đồ và nội dung bộ nhớ thông qua procfs với debugger attach, xuất tệp hoặc gửi dữ liệu qua mạng. Cấu hình Android cũ có arm, x86 và x86_64. Dù biên dịch lại được trên ARM64, serializer hiện ghi trường địa chỉ và offset 32 bit. Vòng đọc theo trang không kiểm số byte trả về trước khi ghi. Chỉ tái dùng thông tin định dạng để viết parser độc lập. |
| [amdump](https://github.com/boykopovar/amdump) | README còn trong chỉ mục mô tả giấy phép MIT, C++17, nguồn procfs và ELF64 core với các segment PT_LOAD. Git clone và URL raw trả repository not found hoặc HTTP 404. Chưa xác minh mã, license file, khả năng build ARM64 hoặc hành vi khi lỗi đọc của bản upstream. Parser dùng [định dạng ELF](https://gabi.xinuos.com/elf/07-pheader.html). |

## Luồng đã triển khai

Import cục bộ → kiểm tra định dạng và tính giới hạn → đóng gói V2 kèm SHA-256 → đưa vào session đã hoàn tất → xem qua Inspector, Hex, Diff và tải archive hiện có. Phiên chỉ xuất hiện sau khi toàn bộ archive và session manifest đã ghi thành công. pmdump và ELF64 được lưu chung dưới định danh loại **imported_memory**. Hash archive xác nhận tính toàn vẹn sau import. Độ tin cậy của thao tác đọc phía trình sinh nguồn được ghi là chưa biết.

Diff yêu cầu hai tệp cùng định dạng trong cùng batch, ghép theo địa chỉ ảo và thuộc tính vùng. Kết quả tính byte chung đã lưu, đếm riêng byte thiếu và giới hạn danh sách khoảng thay đổi chi tiết. Không có đủ bằng chứng định danh tiến trình từ các định dạng này để suy ra vùng tương ứng sau ASLR hoặc restart. Snapshot nhập giữ là bằng chứng nhị phân, chưa phát Observation V1 khi không có decoder schema cho ứng dụng đích.

## Kiểm thử và phần còn thiếu

- Python Windows đạt 44 test, 3 skip native. Python WSL đạt 47 test, gồm hai bản binary fixture native. Node đạt 194/194. **node --check** và **git diff --check** đạt.
- Kiểm tra CLI, HTTP Inspector/Hex/Diff và Chromium headless bằng hai tệp ELF64 AArch64 tổng hợp cùng phiên. HTTP trả đúng byte và một byte thay đổi. Dashboard mở đúng phiên cũ qua URL khi đã có phiên import mới hơn. Kiểm thử cũng xác nhận pmdump giữ phần đã có khi payload bị cắt.
- K40 hiện qua ADB USB với model **ares**, ABI **arm64-v8a**, UID **2000**, SELinux **Enforcing**. Chưa có tiến trình debug đã được xác nhận cấp quyền đọc trực tiếp hoặc snapshot do amdump tạo riêng để kiểm tra tương thích. Chưa có benchmark live về region, throughput, phân vị hoặc tài nguyên. Phần chọn PID/nhóm process cho đọc byte, lifecycle live của reader ngoài và đầu ra Game State vẫn mở.

[Lệnh import và mở phiên](../../tools/mobile-capture/ram-workbench/README.md#import-ảnh-bộ-nhớ-có-sẵn)
