# Lịch sử firmware chính hãng của Vivo Y85A

## Có bản Android 9 trở lên đúng mã PD1730 không?

### Takeaway

Không tìm thấy bản phát hành Android 9 trở lên của Vivo có thể xác thực cho Y85A nội địa `PD1730`. Có dấu vết firmware mang số bản dựng cao hơn `PD1730_A_1.11.19`, nhưng hai bản xác minh được phiên bản hệ điều hành vẫn là Android 8.1.

### Cited Findings

- Google Play liệt kê Vivo Y85A với trường Device là `PD1730`. Vivo Trung Quốc phân biệt Y85A nội địa toàn mạng với Y85 bản China Mobile và công bố Android 8.1, Snapdragon 450, RAM 4 GB, Micro‑USB. [Danh sách thiết bị Google Play](https://storage.googleapis.com/play_public/supported_devices.html#:~:text=vivo%20Y85A) · [Thông số Vivo Trung Quốc](https://www.vivo.com.cn/vivo/param/y85)
- Tài liệu tích hợp và kiểm thử push của Ant/mPaaS ghi Y85, Android 8.1 và hai bản dựng `PD1730_A_1.13.10`, `PD1730_A_1.13.11`. Đây là bằng chứng đương thời về bản dựng và Android, không phải danh mục OTA Vivo. [Tài liệu Ant/mPaaS](https://static-aliyun-doc.oss-cn-hangzhou.aliyuncs.com/file-manage-files/zh-CN/20221009/nunb/%E8%9A%82%E8%9A%81%E7%A7%91%E6%8A%80%20%E6%B6%88%E6%81%AF%E6%8E%A8%E9%80%81%20%E4%BD%BF%E7%94%A8%E6%8C%87%E5%8D%97%2020221009%20%281%29.pdf)
- Có chỉ mục của bên thứ ba cho gói OTA `PD1730_A_5.13.18-update-full_1639463951.zip`. Các trang sửa chữa cũng ghi `PD1730_A_5.13.11` và `5.13.18` với mã nhánh Qualcomm `LA.UM.6.6.r1`. Chỉ mục là dữ liệu công bố của chính các trang này, không xác nhận nguồn gốc gói hoặc phiên bản Android bên trong. Riêng `5.13.18`, hai chỉ mục còn có kích thước rất khác, nên tên tệp không đủ để khẳng định chúng là cùng gói. [Chỉ mục bản ZIP Y85](https://onfix.cn/rom/555351) · [Chỉ mục thứ hai](https://qlmflasherpro.com/index.php?a=downloads&b=folder&id=1721&p_start=7) · [Chỉ mục gói dịch vụ Y85A](https://kurdishfirmware.com/index.php?a=downloads&b=folder&id=14227)
- Tài liệu phần mềm nguồn mở của Xiaomi có nhiều nền tảng họ Qualcomm 89xx gắn nhánh `LA.UM.6.6.r1` với Android Oreo, ví dụ `tissot-o-oss-8.1`, còn Android Pie dùng nhánh khác. Đây là chỉ báo về nền tảng Qualcomm, do đó không thay thế đọc thuộc tính bản dựng trực tiếp từ firmware Vivo. [Danh mục mã nguồn của MiCode](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/README/README.md)
- Gói chính thức cho Y85 trên vivo Việt Nam là `PD1803F_EX_A_1.23.10`. Vivo có hồ sơ phát hành chính thức cho V9 Youth `PD1730BF_EX_A_6.12.13` tại Việt Nam và `PD1730BF_EX_A_6.70.8` tại Ấn Độ. Bản có chữ Android 9 thấy ở chỉ mục V9 Youth dùng `PD1730BF-EX-A-6.12.3`. Chữ `BF_EX` xác định nhánh khác và thông tin cho nhánh này không chứng minh khả năng tương thích Y85A. [Firmware Y85 Việt Nam](https://www.vivo.com/vn/support/upgradePackageData?id=150) · [Firmware V9 Youth Việt Nam](https://www.vivo.com/vn/support/upgradePackageData?id=301) · [Firmware V9 Youth Ấn Độ](https://www.vivo.com/in/support/upgradePackageData?id=14) · [Chỉ mục V9 Youth bên thứ ba](https://azrom.net/rom-vivo-v9-youth-pd1730-all-file-fix-global-firmware/)
- Có các bài tiếng Trung nói chung chung về gói Android 9 tinh gọn, nhưng bài thấy được không đưa bản phát hành có tác giả, tên mã đúng `PD1730`, checksum hay nhật ký khởi động. Bài cũng gọi Y85A là bản Youth, không khớp tên phân loại Vivo. Không dùng làm bằng chứng triển khai. [Bài nêu Android 9](https://www.uanyun.com/post/71801.html) · [Phân loại Vivo](https://www.vivo.com.cn/vivo/param/y85)

### Inferences

- “Đã là bản mới nhất” trên máy chỉ mô tả trạng thái OTA người dùng quan sát với máy này. Các bản dựng số cao hơn tồn tại trong tài liệu thử nghiệm và kho dịch vụ không đủ để suy ra đang có đường cập nhật được Vivo hỗ trợ từ bản hiện tại.
- Đuôi mã phần cứng là tiêu chí loại trừ đầu tiên. Không tải gói của Y85 quốc tế hay V9 Youth chỉ dựa vào phần tên gần giống. Với gói `5.13.x` cùng mã, phiên bản Android và chữ ký vẫn chưa xác minh được.

### Gaps

- Chưa tìm được hồ sơ phát hành chính thức, liên kết tải của Vivo Trung Quốc, thuộc tính firmware đã kiểm tra hoặc checksum được Vivo công bố cho `5.13.11` hay `5.13.18`. Vì vậy không khẳng định Android của họ chỉ từ tên tệp.
- Chưa biết Vivo còn có khả năng cung cấp bản dịch vụ đúng SKU hay không, Android của bản đó là gì, hay có thể cài từ `1.11.19` không cần USB.

## Cài qua Wi‑Fi hoặc bộ nhớ trong có khả thi không?

### Takeaway

Vivo hướng dẫn OTA qua Wi‑Fi cho đúng dòng máy. Cài cục bộ cũng là cơ chế Vivo công bố, nhưng cần gói được xác minh đúng thiết bị, hệ điều hành đích và chữ ký.

### Cited Findings

- Sổ tay Vivo `PD1730` mô tả Wi‑Fi hoặc dữ liệu di động rồi mở Cài đặt → Cập nhật hệ thống. Hãng khuyên sao lưu dữ liệu trước cập nhật. [Sổ tay Vivo PD1730](https://www.vivo.com.cn/instructions/index?modelName=PD1730&modelNameExt=vivo+Y85&pageId=20624)
- Hướng dẫn firmware chung của Vivo yêu cầu tải đúng gói chính thức, đặt tệp nén không giải nén ở gốc bộ nhớ hoặc SD, rồi chọn Cập nhật cục bộ nếu thiết bị có mục này. [Hướng dẫn cài firmware Vivo](https://www.vivo.com/my/support/upgradeCourse)
- AOSP nêu cơ chế kiểm đối chiếu chữ ký OTA với khóa máy tin cậy. Cài từ bộ nhớ hoặc sideload vẫn qua xác thực. [Tài liệu ký bản phát hành Android](https://source.android.com/docs/core/ota/sign_builds)

### Inferences

- Đây sẽ là hướng khả thi không cần USB hoặc quyền root nếu Vivo cung cấp gói Android 9 trở lên đúng `PD1730`, nhưng hiện thiếu gói đó. Câu hỏi còn giá trị gửi hãng là có OTA đầy đủ do Vivo ký từ `PD1730_A_1.11.19` hay không, bản đích chạy Android nào và có hỗ trợ cập nhật cục bộ không.

### Gaps

- Không kiểm tra OTA trực tiếp trên thiết bị và không cài firmware. Chưa xác minh menu cập nhật cục bộ trên đúng bản dựng người dùng đang có.
