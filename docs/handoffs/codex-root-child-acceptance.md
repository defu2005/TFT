# Bàn giao root child acceptance mode

Base 5420413. Nhánh này chỉ kiểm chứng native root reading với tiến trình con do helper khởi chạy, không có arbitrary PID, package hoặc range. Không kết nối riêng với TFT; không đọc process game hoặc tiến trình đang chạy bên ngoài helper.

- root_child_probe.c: root-only, tối đa 4 child, 4096 byte được đăng ký/child, PID giữ ổn định giữa các nhịp, giới hạn sống 90 giây, dọn child khi parent chết.
- root_children.py: khởi chạy helper đã cài tại đường dẫn cố định, kiểm UID/quyền/SHA-256, giới hạn frame, nhận byte và lỗi thật; không tạo byte giả. Không có quyền root hoặc syscall không hỗ trợ thì dừng/ghi lỗi.
- Cùng API /api/owned, lịch single/continuous, per-PID archive V2, hex/diff; UI có mode thử nghiệm riêng ngay trong Lab. Nguồn controlled buffer chỉ là dữ liệu kiểm thử, không xuất Game State.
- Native Linux GCC build thành công với -Wall -Wextra -Werror. Hai tiến trình con thật, ba nhịp, 6 phản hồi unsupported (ENOSYS), 0 byte. Dọn child khi đóng phiên. Chưa xác minh build NDK hoặc transport K40. Backend có thêm 3 unit test; chưa chạy toàn bộ test suite tại thời điểm tạo branch.
- Chưa hoàn thành raw reader cho app tổng quát. Không dùng kết quả này làm bằng chứng đã đọc RAM TFT.
