# Bàn giao Perfetto continuous và ELF/DWARF

Base bcd0c18. Nhánh codex/lab-perfetto-elf. Tích hợp vào dashboard và OwnedJobs hiện có; giữ snapshot engine và raw capture policy nguyên vẹn.

- Perfetto: consent rõ ràng, Android 10+ shell UID 2000, lấy counter chuẩn linux.process_stats 1–60s/200–5000ms, giới hạn buffer và file; giữ report lọc process name, xóa trace toàn thiết bị khi kết thúc thông thường. Không lưu raw RAM hoặc coi metadata là snapshot. Job có PREPARING/CAPTURING/FINALIZING và terminal state, report tải/view cùng Lab. Hủy cục bộ không cam kết dừng remote ngay; hủy lúc query chờ lệnh có timeout. Coverage và trace loss chưa biết.
- ELF: program headers, symbol tables, compilation units, giới hạn đầu ra; chỉ metadata file local, không external debug links, không decompress debug sections. Không giải mã đầy đủ DWARF hoặc live debugging.
- 7 test mới và 5 test cũ chạy local đạt. Test mới là mock device/ELF + logic, không phải Android acceptance. SHA của 3 file mới khớp source đã chạy. Phần tích hợp server/UI chưa chạy full suite hoặc Chromium. Thiếu adb/USB K40, native Trace Processor và pyelftools trong runtime; không xác minh capture trên thiết bị.
- Root raw reader ứng dụng tổng quát và LLDB live attach vẫn ngoài phạm vi thay đổi. Không sử dụng quyền root để vượt hạn chế ứng dụng. Kiểm thử live debugger chỉ với mục tiêu do nền tảng cấp quyền.
