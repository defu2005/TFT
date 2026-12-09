# TFT Control

Chạy từ gốc repo bằng `npm run dashboard` rồi mở [TFT Control](http://127.0.0.1:8765).

Dashboard quản lý một phiên TFT Live Normal và một phiên huấn luyện HUD Student. Nút chạy Live đợi tối đa 25 giây để người dùng chuyển sang cửa sổ TFT duy nhất. Runner kiểm tra tiến trình client, tiền cảnh và vùng ảnh 1920×1080 trước khi gửi chuột. Nút dừng gửi tín hiệu cho phiên của dashboard để đóng video và log. Nó không thoát client TFT hay tự hủy hàng chờ.

## Dữ liệu local

Mặc định dashboard dùng thư mục `%LOCALAPPDATA%/tft-coach` trên Windows. Có thể chọn thư mục khác bằng `TFT_DASHBOARD_HOME`.

- Runner dùng `hud-shared-v1/hud-student-aggregated.npz` nếu SHA-256 trùng checkpoint trong bằng chứng Live. Đặt ảnh hiệu chuẩn vào `dashboard/planning-reference.png` hoặc truyền đường dẫn qua `TFT_DASHBOARD_REFERENCE`. Biến `TFT_DASHBOARD_ADDITIONAL_REFERENCE` cung cấp ảnh hiệu chuẩn bổ sung. Runner dùng Python Windows đã cài các thư viện hiện hành, FFmpeg và Tesseract trong WSL Ubuntu-24.04.
- Huấn luyện dùng `combined-tool-v1/combined-student.npz`. Tạo tệp `dashboard/training-runtime.json` với hai thuộc tính `python` (đường dẫn tuyệt đối đến Python venv) và `goat` (đường dẫn đến checkout engine đã ghim và áp patch). Cũng có thể đặt `TFT_DASHBOARD_TRAIN_PYTHON` và `TFT_GOAT_DIR` khi khởi chạy. [Thiết lập simulator](../../tft-sim/README.md#bản-vá-engine-của-dự-án)
- Mỗi lượt train ghi checkpoint và `report.json` vào thư mục mới. Dashboard luôn dùng checkpoint Live đã xác minh. Giữ nguyên thư mục của phiên thất bại để tra log.
- Phiên Live dùng quy trình quay và audit GPT Gateway hiện có. Audit cần cấu hình gateway trong môi trường khởi chạy, giống runner dòng lệnh.

Chỉ chạy một dashboard trên máy. Nếu dashboard bị đóng bất thường khi train, kiểm tra tiến trình và log trước khi khởi chạy lại. Dashboard giữ khóa phiên để tránh chạy trùng. Nút dừng có thể gửi tín hiệu tới phiên runner hoặc train còn sống của lần mở dashboard trước.
