# ROM cộng đồng Android 9 trở lên trên PD1730

## Có ROM Android 9 trở lên đã chạy trên đúng Vivo Y85A không?

### Takeaway

Chưa tìm được ảnh hệ thống hoặc gói cài có bằng chứng khởi động Android 9+ trên Y85A nội địa `PD1730`. Dấu vết mới đáng chú ý là bản chuyển Global mang nhãn đúng thiết bị được chính người phát hành xác nhận Android 8.1, trong khi một số bài nói Android 9+ không chỉ ra gói hay trộn công cụ dành cho SoC khác.

### Cited Findings

- Tìm công khai bằng tiếng Việt, Anh và Trung theo `PD1730`, `Vivo Y85A`, các từ khóa LineageOS, Pixel Experience, crDroid, AOSP, port, bản cài qua recovery và khởi động. API kho công khai GitHub trả 6 repo cho `PD1730`. Chỉ `bdygito/PD1730_device` nêu đúng Y85A. Các repo khác là thiết bị/phần mềm của V9 `PD1730F` và các hậu tố `PD1730C`, `PD1730E`. Truy vấn `"PD1730" "Android 9"` trả 0 repo. Danh mục LineageOS không có đúng thiết bị. Không suy kết quả GitHub thành không tồn tại ở mọi nơi. [GitHub API](https://api.github.com/search/repositories?q=PD1730) · [API tìm chính xác Android 9](https://api.github.com/search/repositories?q=%22PD1730%22%20%22Android%209%22) · [Danh mục LineageOS](https://wiki.lineageos.org/devices/)
- Repo đúng mã xác định là cây được tạo bằng TWRP Device Tree Generator. Danh sách tệp có kernel nhị phân `prebuilt/kernel`, cấu hình recovery và một fstab, không có mã nguồn kernel riêng hay ảnh `recovery.img` hoặc `system.img` được phát hành. API trả 0 forks, tags, artifacts tại lượt kiểm tra. Cấu hình dẫn `product.version=PD1730_A_1.13.31` cùng fingerprint `8.1.0/OPM1.171019.011`. Các hằng phiên bản/patch dùng khi build recovery không chứng minh Android mới đã khởi động. Team Win chính thức chỉ liệt kê Vivo Y51L, không liệt kê Y85A. [Cây tệp GitHub](https://api.github.com/repos/bdygito/PD1730_device/git/trees/main?recursive=1) · [BoardConfig](https://github.com/bdygito/PD1730_device/blob/main/BoardConfig.mk) · [Bản phát hành GitHub](https://github.com/bdygito/PD1730_device/releases) · [TWRP cho Vivo](https://twrp.me/Devices/Vivo/)
- VNGSMServices, người công bố bản convert, ghi rõ `PD1730_A_1.12.3 Global` là Funtouch OS 4.0, **Android 8.1.0**. Video trình diễn của AzROM cũng gọi đúng `PD1730` và **Android 8.1**. Các chứng cứ này xác nhận phiên bản của hai bản chuyển được công bố. [VNGSMServices](https://vngsmservices.com/index.php?a=articles&b=article&id=39) · [Video trình diễn](https://www.youtube.com/watch?v=8jJYGQ5jeYw)
- Một trang bán gói ghi chung “8.1 / 9” và bảo tự xác nhận phiên bản, đồng thời ghi công cụ **SP Flash Tool (MTK)** trong khi Vivo công bố Y85A là Snapdragon 450. Một bài Trung Quốc khẳng định có Android 9–11+ và nhắc LineageOS/PixelExperience nhưng không có tên tệp, nhà phát triển, liên kết đến release hay ảnh/log boot trên đúng `PD1730`. Đây là các *manh mối bị loại*, không dẫn người dùng đến tải để thử. [Trang bán gói](https://mobifw.com/vivo-y85a-convert-to-global-with-google-play-multilanguage-tested-firmware/) · [Bài Trung Quốc](https://www.uanyun.com/post/71801.html) · [Thông số vivo](https://m.vivo.com.cn/vivo/param/y85)
- Nhãn Android 9 ở dòng `PD1730F_EX` hoặc `PD1730BF_EX` thuộc biến thể V9 trong các tài liệu phát hành. Trang firmware Vivo Việt Nam ghi rõ gói `PD1730BF_EX` cho **V9 Youth**. Bản Android 9 hiển thị tên “vivo Y85” trên Device Info là máy có codename `PD1730C`, Snapdragon 660, thuộc Vivo Z1. [Vivo V9 Youth](https://www.vivo.com/vn/support/upgradePackageData?id=301) · [Vivo Z1 trong Device Info](https://www.deviceinfo.app/devices/vivo/z1/)

### Inferences

- Để công nhận một bản Android 9+ cho Y85A cần dấu vết của đúng `PD1730` trong gói hoặc log và một thiết bị đúng mã đã khởi động. Ảnh có tên hiển thị Y85, số phiên bản Funtouch, số nhánh firmware, giao diện Android mới hoặc cùng họ chipset chưa giải quyết hai điều kiện đó.
- Có thể nghiên cứu port Android riêng theo kiểu máy đời trước Treble. Cây recovery hiện tại chỉ là đầu mối về phần cứng, không cung cấp Android 9. Cần giải quyết hỗ trợ kernel/vendor/driver và khả năng khởi động trên đúng thiết bị trước khi nói đến gói dùng thử. Nghiên cứu không tìm được một port công khai có thể tiếp tục từ đây.

### Gaps

- Không tìm được file phát hành Android 9+, checksum, fingerprint gắn đúng `PD1730`, log boot xác nhận trên Y85A, hoặc người bảo trì công khai nhận bản port. Không có kiểm chứng USB, bootloader hay recovery mới trong lượt nghiên cứu này.
- Không xác minh được cổng firmware bên thứ ba nhánh `5.13.x` bằng nội dung payload trong phạm vi nhóm ROM cộng đồng. Nhóm firmware nghiên cứu riêng.
- Các nguồn tìm kiếm bị giới hạn bởi nội dung diễn đàn riêng, nội dung đã xóa và việc một số trang không có trực chỉ tệp. Kết luận là chưa tìm thấy bằng chứng công khai đủ chuẩn, không khẳng định bất khả thi.

## Điều gì cần có để dùng ROM cộng đồng không USB?

### Takeaway

Có thể đưa tệp vào điện thoại qua Wi-Fi hoặc microSD. Cách đó không cấp quyền cho recovery gốc cài bản tùy chỉnh, và chưa có bằng chứng máy đang có custom recovery hoạt động.

### Cited Findings

- Vivo hướng dẫn tải firmware đúng model, đặt ZIP chưa giải nén ở gốc bộ nhớ điện thoại hoặc thẻ SD, rồi chọn Local upgrade hoặc Install software trong recovery trên máy hỗ trợ phương thức tương ứng. AOSP xác nhận recovery kiểm tra gói bằng khóa tin cậy của nó kể cả sideload. [Hướng dẫn firmware Vivo](https://www.vivo.com/my/support/upgradeCourse) · [Chữ ký OTA của Android](https://source.android.com/docs/core/ota/sign_builds#signatures-and-sideloading)
- Tệp `recovery.fstab` của cây cộng đồng đúng `PD1730` mô tả phân vùng recovery riêng và mục `/external_sd` cho microSD. Đây là cấu hình của cây cộng đồng. Chưa có ảnh recovery công khai, ảnh khởi động hoặc phép thử chứng minh máy người dùng có thể dùng phương thức đó cho ROM tùy chỉnh. [recovery.fstab](https://github.com/bdygito/PD1730_device/blob/main/recovery.fstab) · [Releases của cây cộng đồng](https://github.com/bdygito/PD1730_device/releases)
- Google yêu cầu thiết bị tuân thủ Treble và trạng thái bootloader phù hợp để chạy GSI theo quy trình hỗ trợ. Quan sát trên chính máy qua Treble Info ghi nhận Treble không hỗ trợ, nên không dùng đường GSI tiêu chuẩn. [Điều kiện Google GSI](https://developer.android.com/topic/generic-system-image/#check-device-compliance) · [Nhật ký kiểm tra dự án](../../docs/technical-decisions.md#2026-11-29--kết-quả-treble-info-trực-tiếp-trên-vivo-y85a)

### Inferences

- Chỉ có thể đề xuất đường không USB khả thi trên thiết bị hiện tại khi có đúng ZIP chính hãng, hợp lệ cho firmware đang chạy, hoặc khi máy đã có custom recovery hoạt động cùng đúng ZIP của bản port. Các điều kiện này chưa được chứng minh.
- Có thể kiểm tra giao diện Local upgrade hoặc Recovery bằng mắt mà chưa chọn cài gói nào. Bước xác định nhà phát hành có gói ký đúng `PD1730` là hữu ích hơn việc nạp ảnh dựa trên tên thương mại gần giống.

### Gaps

- Chưa quan sát menu recovery của riêng điện thoại, trạng thái bootloader hoặc custom recovery. Điều này không thay đổi việc chưa có bản Android 9+ đúng mã để chọn cài.
