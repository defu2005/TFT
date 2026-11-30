# Bàn giao RAM Snapshot Lab V2

Nhánh `codex/ram`, ngày 2026-11-30. Hoàn thành triển khai và kiểm thử trên K40 cho pipeline V2 của tiến trình mẫu.

- [Audit và kết quả kiểm thử](../RAM_SNAPSHOT_AUDIT.md) ghi pipeline từ nhánh tham chiếu, danh sách file, trạng thái từng phase và benchmark.
- [README của Lab](../../tools/mobile-capture/ram-workbench/README.md) ghi cách build ARM64, chạy server, gọi API và kiểm tra archive offline.
- Đã kiểm tra capture đơn, timeout, chụp lặp, dừng, xác minh SHA-256 và diff trên archive K40. Log chi tiết ngoài Git trong `%LOCALAPPDATA%/tft-capture-evidence/ram-workbench-tools/`.
- Đã thử bộ chọn USB, tiến độ, hủy và ngắt transport giữa lúc K40 đang truyền. Kiểm tra lại sau khi ADB nhận thiết bị, capture đủ byte và dọn các tệp tạm còn sót. Audit liệt kê phần reader cần kiểm thử tiếp.

## RAM và log fixture mobile ngày 30/11/2026

Nhánh `codex/mobile-fixture-telemetry` lấy RAM Lab ở `0286a5b9` và cherry-pick nền Observation V1, cùng phần validator V1 tương thích `39fb629`. Fixture có chế độ build riêng để ghi một state tổng hợp vào RAM do chính nó cấp phát và phát tag `TFTCoachFixture` trên Android. Tiếp tục dùng lifecycle single/continuous và archive V2 hiện có. CLI chỉ giữ bản ghi log của phiên USB đã chọn và xuất hai stream Observation V1 có SHA-256 dẫn về bằng chứng tương ứng. Hai stream được ghép theo ID và sequence để chấm sự đồng nhất. Lệch từng trường được ghi trong báo cáo. Nhãn dữ liệu là synthetic và set/patch để null.

Lượt Linux native đã chạy 120 lần self-capture, tạo 3.003.012 byte archive và 120 bản ghi logger qua stderr. Độ trễ từ lúc chạy binary đến khi đóng archive có p50/p95/p99 là 2,961/5,724/8,430 ms trong lần đo này. Audit nhận 240 observation, 120/120 cặp khớp và 0 sequence gap. Test hồi quy bao phủ sai giá trị, mất log, nhầm phiên, log trùng và lọc theo USB transport. Các số liệu đo kiểm chứng đường dữ liệu trên host Linux.

Cloud phiên này thiếu ADB và USB. Hiện chưa có phép đo logcat, dữ liệu trận TFT từ RAM/log hoặc thử nghiệm Android NDK trên K40. Dùng hướng dẫn build và thu một phiên USB ở Lab để kiểm chứng thiết bị, đối chiếu số cặp, tỷ lệ log thiếu và hiệu năng. Nếu có log hoặc export debug TFT được cấp phép, việc tiếp theo là kiểm tra schema, các trường thực có và provenance trước khi viết adapter dữ liệu thật. [Cách chạy](../../tools/mobile-capture/ram-workbench/README.md#thử-telemetry-ram-và-log-của-fixture-trên-android)
