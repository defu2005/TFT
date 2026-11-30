# Bàn giao reader ngoài cho package Android debug

Ngày 2026-11-30. Nhánh **codex/ram-debug-reader**, dựa trên **ec48fb9a**. Commit trước chỉ nhập pmdump và ELF64. Đợt này triển khai đường đọc native và nối vào Job Manager, transport USB, Archive V2, Inspector và Diff sẵn có.

## Lựa chọn kỹ thuật

- Android **run-as** cấp UID của package được cấu hình và binary từ NDK gọi **process_vm_readv**. Linux giữ kiểm tra quyền đọc chéo tiến trình. Reader kiểm UID, tên và start ticks qua một proc descriptor ổn định trước và sau từng lần đọc. Job chỉ dùng các PID đã chọn lúc tạo phiên. [Android Native Debugging](https://developer.android.com/studio/debug) · [process_vm_readv](https://man7.org/linux/man-pages/man2/process_vm_readv.2.html)
- pmdump dùng debugger attach và procfs trong mã tham chiếu, có hạn chế địa chỉ 32 bit khi xuất định dạng gốc. amdump vẫn thiếu mã nguồn upstream truy cập được. Phương án đã chọn có API đọc native ARM64 và giữ nguyên các kiểm tra kernel.
- Giới hạn 256 KiB dữ liệu thực mỗi PID mỗi lần chụp. Coverage theo byte thực nhận, gồm vùng đủ, một phần và chưa thử. Lỗi từng vùng được ghi lại. Một trang đọc lỗi có thể do vùng đã thay đổi hoặc không đọc được; reader ghi read_failed nếu chưa có bằng chứng để xác nhận unmapped. Snapshot là phép đọc tuần tự và tiến trình tiếp tục chạy, nên dữ liệu giữa các vùng có thể khác thời điểm.
- Một nhịp chia deadline cho các PID, tuần tự và lưu độc lập. Nhịp bỏ, byte vượt ngân sách và PID đã đổi có lý do riêng. Thư mục archive tồn tại qua lỗi phiên. Khi USB đổi transport cần tạo job mới. Tệp triển khai tạm trong sandbox được dọn khi job kết thúc, hoặc ở lần chạy sau cùng thiết bị và package khi server còn chạy.
- Dùng API loopback hiện có và dashboard hiện có để theo dõi, kiểm hash, xem hex và diff. Đầu ra là bằng chứng raw. Chưa có decoder được duyệt cho Game State.

## Kiểm chứng

| Phép thử | Kết quả |
| --- | --- |
| Build Android NDK r27d, API 24 | Build **ELF64 AArch64 PIE**, cảnh báo được kiểm với **-Wall -Wextra -Werror** |
| Đọc tiến trình bên ngoài thật trên Ubuntu WSL | Tiến trình **sleep** chạy riêng cùng UID 10000, do reader có quan hệ tiến trình cha hợp lệ. 35 mapping, 6 vùng đọc đủ, 1 vùng một phần và **262.144 byte**. Prefix ELF đúng, ZIP V2 mở lại và SHA-256 khớp. Dừng ở byte budget. |
| Lịch nhiều PID và continuous | Test backend chạy hai nhịp, hai PID với transport giả lập. PID bị từ chối không làm mất archive PID còn lại. Test kiểm cả diff cùng PID và từ chối diff khác PID. |
| Regression | **194 Node** và **50 backend WSL** đạt. |
| K40 ares | ADB UID 2000, SELinux Enforcing. Package TFT Mobile VN hiện trả **package not debuggable** với run-as. Chưa có package debug bên ngoài được cấp quyền để chạy reader. |

**Nghiệm thu K40 còn mở** cho đọc một PID, nhiều PID và continuous. Chưa đo độ phủ, throughput, các phân vị độ trễ hay tài nguyên của reader live trên Android. Cần tên hoặc bản cài package debug được cấp quyền, cùng một hoặc nhiều PID đang chạy. Xác minh byte có ý nghĩa với mẫu đối chiếu của app rồi mở lại archive và đo chụp lặp.

## Kiểm tra quyền và chọn reader trên dashboard

Thêm **POST /api/owned/access** để trả UID và chế độ ADB, bằng chứng quan sát root, SELinux và trạng thái riêng của Shell, Debug, Root. Thêm **POST /api/owned/debug-targets** để xác minh run-as và liệt kê process ứng viên theo package đã cấu hình. Dashboard dùng chung bộ chọn USB, package, lịch chụp, Job Manager và Inspector. Chọn một hoặc nhiều PID ngay trên dashboard để gửi job debug.

Chromium kiểm tra trên **K40 thật** thấy ADB UID **2000**, **SELinux Enforcing**, **ro.debuggable=1** và trạng thái root chưa xác minh. Root chỉ được đánh dấu đã xác minh khi ADB trả UID 0. Debug Reader gửi đúng hai PID và cấu hình continuous trong phép thử giao diện với transport giả lập. Build Android ARM64 thành công, **53 test backend và 194 test Node** đạt.

Shell và Root hiện chỉ kiểm tra quyền thực thi. Chưa có đường đọc byte hoặc benchmark cho hai chế độ. Trên K40 chưa có tiến trình root được cấp quyền để nghiệm thu. Phần Debug Reader vẫn chờ package debug được cấp quyền. Trạng thái build hoặc UID không được dùng làm bằng chứng quyền đọc bộ nhớ.
