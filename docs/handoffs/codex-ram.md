# Bàn giao RAM Snapshot Lab V2

Nhánh `codex/ram`, ngày 2026-11-29. Hoàn thành mốc triển khai và kiểm thử cục bộ. Kiểm thử V2 trên K40 đang chờ thiết bị hiện trong ADB.

- [Audit và kết quả kiểm thử](../RAM_SNAPSHOT_AUDIT.md) ghi pipeline từ nhánh tham chiếu, danh sách file, trạng thái từng phase và benchmark.
- [README của Lab](../../tools/mobile-capture/ram-workbench/README.md) ghi cách build ARM64, chạy server, gọi API và kiểm tra archive offline.
- Khi K40 hiện trong ADB với UID shell, chạy một snapshot, một lần timeout và một phiên lặp rồi dừng giữa chừng. Đối chiếu byte trong hai trang thử nghiệm, vùng `PROT_NONE` trong inventory, hash ZIP đã tải, log USB và việc worker đã thoát. Ghi kết quả và số đo thiết bị vào audit trước khi triển khai diff.
