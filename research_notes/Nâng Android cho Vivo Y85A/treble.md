# Project Treble và GSI trên Y85A

## Y85A PD1730 có đường nâng qua GSI không?

### Takeaway

Treble là một khả năng có cơ sở để kiểm tra trên Y85A xuất xưởng Android 8.1. Chưa tìm thấy ảnh Android 9+ có báo cáo khởi động thành công trên đúng PD1730, và thiết bị không đáp ứng điều kiện xuất xưởng Android 9+ trong hướng dẫn GSI dành cho nhà phát triển của Google.

### Cited Findings

- Vivo xác định Y85A nội địa trong trang thông số Y85 với Android 8.1 và Snapdragon 450. Google thông báo Project Treble áp dụng cho thiết bị mới ra mắt cùng Android O trở lên. [Thông số Vivo](https://www.vivo.com.cn/vivo/param/y85) · [Thông báo Project Treble](https://android-developers.googleblog.com/2017/05/here-comes-treble-modular-base-for.html)
- Google ghi điều kiện GSI cho nhà phát triển là bootloader mở khóa, Treble đầy đủ và xuất xưởng Android 9+. Máy được nâng lên Android 9 từ bản cũ có thể hỗ trợ hoặc không. Google cảnh báo máy không tương thích có thể mất khả năng khởi động. [Kiểm tra điều kiện GSI](https://developer.android.com/topic/generic-system-image/)
- AOSP ghi Android 9 đổi sang binder64 ngay cả với GSI 32-bit, bắt buộc VNDK và đổi yêu cầu Keymaster để hỗ trợ khởi động GSI. Android 12 loại bỏ các thích nghi dành cho thiết bị 8.0/8.1 chưa hỗ trợ Treble đầy đủ. AOSP có ghi ảnh legacy cho một số máy đã được nâng chính thức từ Android 8.x lên Android 10, điều này chưa được xác nhận cho Y85A. [Chi tiết ảnh hệ thống AOSP](https://source.android.com/docs/core/tests/vts/gsi)
- Danh mục Vivo của TrebleDroid hiện liệt kê Y20 2021/Y12s. Tìm chính xác Y85A và PD1730 trong wiki không có khớp. [Danh mục Vivo của TrebleDroid](https://github.com/TrebleDroid/treble_experimentations/wiki/vivo)
- Công cụ Device Info ghi một mẫu có chuỗi hiển thị vivo Y85 chạy Android 9, nhưng trang xác định đó là vivo Z1, bo Snapdragon 660, mã PD1730C. [Bản ghi vivo Z1](https://www.deviceinfo.app/devices/vivo/z1/)

### Inferences

- Không suy ra có Android 9 cho Y85A từ bản ghi PD1730C. Tuyên bố hỗ trợ Treble và kiến trúc arm64 chỉ là bước sàng lọc, chưa xác định được ảnh hệ thống chạy với vendor, cấu hình phân vùng, binder và Keymaster của PD1730.
- Không thấy trong TrebleDroid không chứng minh bất khả thi về kỹ thuật, song không có căn cứ để chỉ định ảnh GSI cần cài.

### Gaps

- Chưa có kết quả đọc Treble/VNDK/ABI/slot trên chiếc Y85A đang dùng và chưa xác minh được đường mở khóa bootloader do Vivo hỗ trợ cho PD1730.
- Chưa tìm được ảnh Android 9+ kèm bằng chứng boot và phần cứng hoạt động trên đúng PD1730.

## Kiểm tra tại chỗ khi USB chỉ sạc

### Takeaway

Có thể chẩn đoán trên máy bằng ứng dụng đọc thông số. Android 8.1 không có DSU Loader, còn quy trình ADB Wi-Fi mặc định cho bản này cần USB dữ liệu ban đầu.

### Cited Findings

- Treble Info mã nguồn mở có bản Android 5.1 trở lên và không cần root. Đọc các trường Treble support, VNDK (phiên bản), system architecture, slot A-only/A/B, binder64 và system-as-root. [Gói Treble Info chính thức trên F-Droid](https://f-droid.org/packages/tk.hack5.treblecheck/)
- Google giới thiệu Dynamic System Updates từ Android 10. DSU Loader trong Cài đặt xuất hiện từ Android 11. [Tài liệu DSU](https://developer.android.com/topic/dsu)
- Google ghi chế độ ADB không dây cho Android 10 trở xuống cần kết nối USB lần đầu. [Tài liệu ADB](https://developer.android.com/tools/adb#wireless)

### Inferences

- Có thể tải Treble Info trực tiếp trên Y85A qua Wi-Fi để đọc thông số, không cần USB và không ghi phân vùng hệ thống. Nếu app báo Treble không hỗ trợ thì dừng nhánh GSI. Nếu có, kết quả chỉ phục vụ tra cứu, chưa đủ để chọn ảnh hệ thống.
- Việc USB chỉ sạc chưa xác định hỏng cáp, cổng, hay cấu hình. Nó vẫn chặn đường Fastboot thông thường trong điều kiện đã báo. DSU cũng chưa khả dụng với Android đang chạy.

### Gaps

- Chưa có ảnh kết quả Treble Info từ máy người dùng hoặc xác nhận USB có thể truyền dữ liệu trong chế độ khởi động khác.

