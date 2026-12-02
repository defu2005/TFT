# Firmware Vivo PD1730 và cài cục bộ

## Có firmware Android 9 trở lên có thể xác minh cho Y85A PD1730 không?

### Takeaway

Không tìm được bản Vivo công bố kèm Android 9+ và đúng `PD1730`. Có chỉ mục bên thứ ba ghi nhiều tệp `PD1730_A_5.x`, nhưng chưa có thông tin Android trong gói, chữ ký đối chiếu hoặc chứng cứ khởi động trên Y85A.

### Cited Findings

- Vivo Trung Quốc gọi Y85A là biến thể hỗ trợ đầy đủ mạng, xuất xưởng Android 8.1, Snapdragon 450 và hỗ trợ thẻ nhớ đến 256 GB. Bảng kiểm thử push của Ant/mPaaS còn ghi hai bản dựng đúng mã `PD1730_A_1.13.10` và `1.13.11` vẫn dùng Android 8.1. [Vivo Y85/Y85A](https://www.vivo.com.cn/vivo/param/y85) · [Tài liệu Ant/mPaaS](https://docs-aliyun.cn-hangzhou.oss.aliyun-inc.com/assets/attach/87479/AntCloud_zh/1617180712332/%E6%B6%88%E6%81%AF%E6%8E%A8%E9%80%81%2849576%2920210331163905.pdf)
- ONFIX ghi tên `PD1730_A_5.13.18-update-full_1639463951.zip` (3072 MB), ẩn liên kết tệp sau thanh toán. QLMFlasherPro ghi tên gần giống có hậu tố `_CN.zip` và 8,62 GB. Các dung lượng khác nhau và xuất xứ chưa đối chiếu, nên không coi hai bản ghi là cùng một tệp. HalabTech ghi thêm các bản `5.13.2`, `5.13.6`, `5.13.11` và bản dịch vụ `5.13.18`, nhưng không công bố Android đích trên trang danh mục. [ONFIX](https://onfix.cn/rom/555351) · [QLMFlasherPro](https://qlmflasherpro.com/index.php?a=downloads&b=folder&id=1721&p_start=7) · [Danh mục HalabTech](https://support.halabtech.com/index.php?a=downloads&b=folder&id=84598)
- Tên gói dịch vụ được lập chỉ mục cho `1.13.18`, `1.13.31`, `5.10.3` và `5.13.18` đều mang nhánh Qualcomm `LA.UM.6.6.r1-03400-89xx.0`. Danh mục Xiaomi đối chiếu họ `LA.UM.6.6.r1` với Oreo trên nền tảng Qualcomm tương tự. Đây là chỉ dấu từ tên gói, chưa phải xác định Android bên trong firmware Vivo. [Danh mục PD1730](https://support.halabtech.com/index.php?a=downloads&b=folder&id=84598) · [Danh mục kernel MiCode](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/README/README.md)
- Trang tải firmware Vivo Trung Quốc được hướng dẫn chính hãng trỏ tới trang chủ trong lần kiểm tra. Bản danh mục cũ truy cập được với tham số `NoCookies` không có Y85 trong nội dung công khai mà công cụ đọc được. [Trang firmware](https://www.vivo.com.cn/upgrade/index) · [Trang danh mục cũ](https://www.vivo.com.cn/upgrade/index.cfm?NoCookies=Yes)
- Gói ở Vivo Việt Nam là `PD1803F_EX_A_1.23.10` cho Y85 và `PD1730BF_EX_A_6.12.13` cho V9 Youth. Cả hai mã khác `PD1730_A`. [Y85](https://www.vivo.com/vn/support/upgradePackageData?id=150) · [V9 Youth](https://www.vivo.com/vn/support/upgradePackageData?id=301)

### Inferences

- Cần tệp nguồn rõ ràng, đọc offline metadata hoặc thuộc tính bản dựng hệ thống, xác nhận mẫu đích và Android 9 (SDK 28) trở lên, rồi đối chiếu chữ ký với khóa stock. Số `5.13.18` và chữ “official” trên trang dịch vụ không xác minh điều đó. Kiểm tra hash nếu có bản Vivo công bố sẽ giúp kiểm tra nguồn và tính toàn vẹn.
- Đừng coi gói dành cho `PD1730BF_EX`, `PD1730F_EX` hoặc `PD1803F_EX` là phần mềm Y85A chỉ vì nhà bán hàng đặt chung danh mục hoặc tên sản phẩm giống nhau.

### Gaps

- Không lấy được package từ nguồn công khai tin cậy để đọc `META-INF/com/android/metadata`, `ro.build.version.*` hoặc xác minh chữ ký. Do đó chưa biết chắc `5.13.18` dùng Android 8.1, 9 hay phiên bản khác. Không có bằng chứng cài thành công từ `PD1730_A_1.11.19`.

## Cài không USB bằng kênh chính hãng

### Takeaway

Vivo hướng dẫn cài gói đầy đủ từ bộ nhớ trong hoặc thẻ SD qua stock recovery, và tài liệu riêng mô tả chế độ recovery tải bản mới qua Wi-Fi nếu có menu. Vướng mắc thực tế là chưa tìm được gói Android 9+ được xác minh cho máy và chưa xác nhận menu tải qua Wi-Fi trên bản recovery cụ thể.

### Cited Findings

- Tài liệu của Vivo Trung Quốc nêu `Install update software` rồi chọn bộ nhớ trong hoặc SD và tệp nguyên ZIP. Hướng dẫn của Vivo Malaysia còn ghi `Settings > System update > Local upgrade` nếu máy có mục đó. [Hướng dẫn nội địa](https://www.vivo.com.cn/service/static/cloud-service) · [Hướng dẫn Cập nhật cục bộ](https://www.vivo.com/my/support/upgradeCourse)
- Hỗ trợ Vivo Trung Quốc nêu hai đường dẫn recovery: `Install system software > Update latest version online` hoặc `System Repair`, kết nối Wi-Fi để lấy bản hãng cung cấp. Hãng lưu ý một số máy không có hai mục này. [Hỗ trợ Vivo về khôi phục hệ thống](https://www.vivo.com.cn/service/questions?categoryId=139)
- Android yêu cầu gói OTA có chữ ký đúng khóa được hệ thống hoặc recovery chấp nhận. Chuyển tệp qua SD thay cho USB không thay đổi khâu kiểm tra chữ ký. [Tài liệu AOSP](https://source.android.com/docs/core/ota/sign_builds#signatures-and-sideloading)
- Sổ tay đúng `PD1730` mô tả Cài đặt → Cập nhật hệ thống khi có Wi-Fi hoặc dữ liệu di động. [Sổ tay vivo Y85](https://www.vivo.com.cn/instructions/index?androidVersion=1.0&funtouchVersion=1.0&modelName=PD1730&modelNameExt=vivo+Y85&pageId=20624&scrollTop=)

### Inferences

- Có thể kiểm tra kênh hệ thống hoặc hỏi hỗ trợ Vivo Trung Quốc bằng đúng mã gốc và nhánh hiện tại. Câu hỏi cụ thể: 请问 vivo Y85A（PD1730，中国全网通版，当前 PD1730_A_1.11.19）有官方签名的 Android 9 或更高版本完整升级包吗？能否通过 Recovery 从手机存储或 SD 卡安装？
- Nếu menu hồi phục tải online có trên đúng máy, kết quả chỉ là bản máy chủ Vivo cấp cho SKU này. Chức năng đó không có nghĩa hãng có bản Android mới hơn.

### Gaps

- Chưa trực tiếp mở recovery trên máy và chưa cài gói, nên chưa xác nhận menu bộ nhớ trong, SD hoặc khôi phục Wi-Fi hoạt động trên bản người dùng.

