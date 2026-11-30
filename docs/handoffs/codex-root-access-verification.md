# Bàn giao xác minh quyền root

Base e2bb9c8 (codex/ram-debug-reader). Nhánh codex/root-access-verification. Phạm vi chỉ là chẩn đoán UID root; không triển khai raw reader root cho ứng dụng ngoài.

- Giữ UID ADB và UID root qua su tách biệt. Người vận hành phải chủ động bấm nút kiểm tra; lệnh cố định chỉ lấy UID với timeout 8 giây. Không tự bật quyền hoặc thay đổi chính sách bảo vệ.
- API giữ tương thích request device_id cũ và nhận tùy chọn probe_root boolean. Root đã xác minh không làm thay đổi trạng thái quyền đọc byte hoặc điều kiện Debug Reader.
- Thêm bốn test mock cho UID 0 qua su, su không xác minh được, ADB root không gọi su, validation request. Test cũ tiếp tục kiểm tra việc dò thông thường không gọi su.
- Chưa nghiệm thu trên K40; cần kiểm tra quyền root trực tiếp từ dashboard và chạy suite backend. Root raw capture, quyền đọc TFT và benchmark Android vẫn chưa hoàn thành. Không đổi native reader, không đưa thêm fixture thay thế.
