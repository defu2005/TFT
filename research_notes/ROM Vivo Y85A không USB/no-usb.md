# Cài firmware Vivo Y85A khi thiếu USB dữ liệu

## Gói Vivo chính hãng có thể cài không cần cáp không?

### Takeaway

Có đường cập nhật không cần USB khi tìm được gói chính hãng đúng PD1730 và được firmware hiện tại chấp nhận. Sổ tay riêng Y85 chỉ xác nhận OTA qua Wi-Fi, còn tài liệu dịch vụ Vivo hướng dẫn cài gói đầy đủ từ bộ nhớ máy hoặc thẻ SD bằng Recovery và một số phiên bản có Cập nhật cục bộ.

### Cited Findings

- Sổ tay Vivo Y85 với tham số model PD1730 hướng dẫn bật WLAN, vào Cài đặt → Cập nhật hệ thống, rồi tải/cài bản được máy phát hiện. Người dùng đã báo máy hiện Android 8.1 và Cập nhật hệ thống báo đã mới nhất tại PD1730_A_1.11.19. [Sổ tay đúng mã PD1730](https://www.vivo.com.cn/instructions/index?androidVersion=1.0&funtouchVersion=1.0&modelName=PD1730&modelNameExt=vivo+Y85&pageId=20624&scrollTop=)
- Vivo Trung Quốc hướng dẫn lấy gói firmware đầy đủ đúng mẫu từ trang hãng, để nguyên gói tải xuống ở thư mục gốc bộ nhớ máy hay thẻ SD. Từ máy đang tắt, hướng dẫn dùng nguồn + tăng âm lượng, chọn Recovery nếu qua màn Fastboot, rồi mục cài phần mềm cập nhật và chọn bộ nhớ máy/thẻ SD (tùy mẫu). Đây là tài liệu chung về khôi phục hệ thống, chưa quan sát Recovery trên máy cụ thể. Nguồn này còn khuyên sao lưu và xóa dữ liệu trước khi cài khôi phục. Không cần thực hiện xóa dữ liệu chỉ để xác minh ROM hoặc kiểm tra menu. [Hướng dẫn Vivo Trung Quốc](https://www.vivo.com.cn/service/static/cloud-service) · [Hướng dẫn chi tiết các menu Recovery](https://kefu.vivo.com.cn/robot/imgmsgData/8aca31bd7fa64119950b9fe43c7b358d/index_1.html?t=04)
- Vivo Malaysia và Đài Loan hướng dẫn dùng Cài đặt → Cập nhật hệ thống → biểu tượng cài đặt → Cập nhật cục bộ nếu Android còn chạy và menu có sẵn. Hướng dẫn Malaysia cũng ghi Recovery → Install software → Phone memory. Hướng dẫn Đài Loan nói gói hạ phiên bản bị hạn chế từ Android 8 và trang hỗ trợ có thể khác khu vực. [Vivo Malaysia](https://www.vivo.com/my/support/upgradeCourse) · [Vivo Đài Loan](https://www.vivo.com/tw/support/system-update-course)
- AOSP xác nhận Recovery kiểm tra chữ ký OTA với khóa đã lưu sẵn, kể cả nếu gói được sideload, và gói qua Android đang chạy thường được kiểm tra ở Android lẫn Recovery. Verified Boot ở trạng thái locked tải hệ thống được chuỗi tin cậy chấp nhận. [Chữ ký OTA](https://source.android.com/docs/core/ota/sign_builds#signatures-and-sideloading) · [Verified Boot](https://source.android.com/docs/security/features/verifiedboot/device-state)
- Vivo Y85/Y85A nội địa theo thông số hãng hỗ trợ mở rộng bộ nhớ 256 GB và dùng Micro-USB. Gói Y85 trên vivo Việt Nam tự định danh PD1803F_EX_A_1.23.10, nên loại khỏi danh sách firmware PD1730. [Thông số Vivo nội địa](https://www.vivo.com.cn/vivo/param/y85) · [Gói Việt Nam](https://www.vivo.com/vn/support/upgradePackageData?id=150)

### Inferences

- Có thể tải ZIP đúng máy ngay trên điện thoại qua Wi-Fi hoặc chép bằng đầu đọc thẻ rồi lắp vào; USB dữ liệu của điện thoại không phải điều kiện cho việc cài OEM theo cách này. Cần xác minh mã sản phẩm, bản đích thực sự Android 9+, ký bởi khóa được máy chấp nhận, và có điều kiện nâng từ bản gốc nếu là OTA gia tăng. Số phiên bản hoặc đổi tên tệp không đủ để thiết lập các điều kiện đó.
- Không cần và không nên đề xuất reset chỉ để tìm ROM. Với gói chưa xác minh, bài kiểm tra an toàn là xác định menu sẵn có và thu metadata công khai, chưa cài.
- “Cập nhật cục bộ” và “Recovery thẻ SD” là hai giao diện khác nhau; có thể thiếu một mục tùy firmware, chưa suy ra điều đó từ sổ tay đúng model.

### Gaps

- Chưa quan sát menu Local Upgrade hay Recovery trên chính firmware 1.11.19. Không có kết quả thử cài, không xác định được stock recovery chấp nhận thẻ microSD hay chỉ bộ nhớ trong trên máy cụ thể.
- Chưa tìm được gói Android 9+ đúng model và chữ ký được xác minh. Trang danh mục tất cả firmware Vivo Trung Quốc mở được nhưng không thấy mục Y85 hiện hữu trong lần tìm kiếm, không chứng minh rằng hãng chưa từng có gói khác.

## ROM tùy chỉnh có đường cài không USB không?

### Takeaway

Có thể cài ZIP từ thẻ SD **nếu đã có custom recovery tương thích khởi động được** và có đúng ROM phát hành. Cả hai điều kiện chưa xác minh được trên Vivo Y85A này. Cách chuyển tệp qua Wi-Fi độc lập với khả năng khởi động vào recovery và quyền ghi phân vùng.

### Cited Findings

- Team Win xác nhận TWRP có thể cài ZIP flashable từ thẻ SD tháo rời qua mục Install nếu recovery đọc được thẻ. Dự án PD1730_device ghi là cây cấu hình recovery, không thấy bản phát hành khả dụng ở tab Releases. [TWRP FAQ](https://twrp.me/faq/noos.html) · [Kho PD1730](https://github.com/bdygito/PD1730_device) · [Trang Releases](https://github.com/bdygito/PD1730_device/releases)
- Tài liệu Google chỉ hỗ trợ pairing ADB Wi-Fi cho điện thoại từ Android 11. Trên Android 10 trở xuống bảng hướng dẫn yêu cầu kết nối ADB qua USB ban đầu, do đó không có điều kiện để khởi tạo đường này trên stock 8.1 hiện tại. [ADB qua Wi-Fi](https://developer.android.com/tools/adb#wireless)
- AnyDesk là ứng dụng điều khiển chạy trong Android và các plugin cung cấp quyền nhập trong Android. Fastboot/Recovery là môi trường khởi động riêng, nên phiên AnyDesk sẽ mất khi chuyển môi trường. [AnyDesk Android](https://support.anydesk.com/docs/anydesk-for-android) · [Fastboot Android](https://source.android.com/docs/setup/test/running)
- Google giải thích bootloader mặc định khóa ngăn ghi các phân vùng. Quy trình mở có hỗ trợ tùy thiết bị và thao tác xác nhận tại máy, có thể xóa dữ liệu. [Tài liệu bootloader Android](https://source.android.com/docs/core/architecture/bootloader/locking_unlocking)

### Inferences

- ADB Wi-Fi không thay Fastboot. AnyDesk có thể giúp chuyển hoặc mở một tệp trước lúc khởi động lại nhưng không cấp quyền ghi phân vùng và không thể thao tác trong Fastboot/Recovery.
- Việc chấp nhận hỏng máy không làm thay đổi tính tương thích của dữ liệu hệ thống hay giải quyết thiếu đường khôi phục. Lượt trước đã quan sát trực tiếp Treble Info báo không hỗ trợ Treble trên firmware hiện tại, nên GSI tiêu chuẩn không phải phương án thay thế. [Điều kiện GSI](https://developer.android.com/topic/generic-system-image/)

### Gaps

- Chưa thấy custom recovery có file tải và bằng chứng khởi động đúng PD1730, chưa xác nhận máy từng cài recovery như vậy, và chưa xác minh gói ZIP Android 9+ đúng máy.
- Chưa kiểm tra tình trạng bootloader hiện tại. Không có phương pháp mở khóa chính hãng từ điện thoại mà không cần USB được xác minh cho PD1730.
