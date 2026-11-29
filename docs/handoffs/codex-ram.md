# Bàn giao RAM Snapshot Lab V2

Nhánh `codex/ram`, ngày 2026-11-30. Hoàn thành triển khai và kiểm thử trên K40 cho pipeline V2 của tiến trình mẫu.

- [Audit và kết quả kiểm thử](../RAM_SNAPSHOT_AUDIT.md) ghi pipeline từ nhánh tham chiếu, danh sách file, trạng thái từng phase và benchmark.
- [README của Lab](../../tools/mobile-capture/ram-workbench/README.md) ghi cách build ARM64, chạy server, gọi API và kiểm tra archive offline.
- Đã kiểm tra capture đơn, timeout, chụp lặp, dừng, xác minh SHA-256 và diff trên archive K40. Log chi tiết ngoài Git trong `%LOCALAPPDATA%/tft-capture-evidence/ram-workbench-tools/`.
- Đã thử bộ chọn USB, tiến độ, hủy và ngắt transport giữa lúc K40 đang truyền. Kiểm tra lại sau khi ADB nhận thiết bị, capture đủ byte và dọn các tệp tạm còn sót. Audit liệt kê phần reader cần kiểm thử tiếp.
