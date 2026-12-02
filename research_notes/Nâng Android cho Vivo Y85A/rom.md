# ROM cộng đồng và yêu cầu TFT Mobile

## Có bản Android 9 trở lên được kiểm chứng cho Y85A PD1730 không?

### Takeaway

Chưa xác minh được bản Android 9 trở lên đã khởi động và sử dụng được trên đúng Vivo Y85A nội địa PD1730. Có một cây mã nguồn recovery đúng mẫu, có giá trị đối chiếu phiên bản firmware, nhưng repo chưa công bố bản phát hành hay kết quả khởi động.

### Cited Findings

- Tìm trực tiếp API GitHub theo từ khóa PD1730 thu được 6 repo, chỉ có `bdygito/PD1730_device` nêu rõ Y85/Y85A. Các repo còn lại là firmware dump của V9 PD1730F hoặc cây dữ liệu cho biến thể PD1730C/E. README của bdygito xác định đúng Vivo Y85/Y85A và ghi công cụ tạo cây thiết bị TWRP. API repo trả danh sách releases, issues trống và 0 Actions artifacts tại thời điểm kiểm tra. [Tìm repo qua API GitHub](https://api.github.com/search/repositories?q=PD1730) · [README](https://github.com/bdygito/PD1730_device) · [Releases](https://github.com/bdygito/PD1730_device/releases) · [Actions artifacts](https://api.github.com/repos/bdygito/PD1730_device/actions/artifacts)
- Trong chính dòng cấu hình kernel của cây thiết bị đúng mẫu đó, `product.version=PD1730_A_1.13.31` đi cùng `fingerprint.abbr=8.1.0/OPM1.171019.011`. Tệp sản phẩm cũng ghi fingerprint nền Android 8.1.0. Mục `PLATFORM_VERSION := 16.1.0` xuất hiện trong phần tùy biến cấu hình recovery, nên không có giá trị xác nhận Android 16 đang chạy hay có OTA Android 16. [BoardConfig](https://github.com/bdygito/PD1730_device/blob/main/BoardConfig.mk) · [Cấu hình sản phẩm](https://github.com/bdygito/PD1730_device/blob/main/omni_PD1730.mk)
- Kiểm tra cây mã nguồn chính thức LineageOS qua API GitHub (nhánh main, cây không bị cắt, 786 đường dẫn trong `_data/devices/`) không khớp tên Vivo, PD1730 hay Y85. Team Win chỉ liệt kê Vivo Y51L (pd1510) trong trang thiết bị Vivo hiện hành. [LineageOS](https://github.com/LineageOS/lineage_wiki/tree/main/_data/devices) · [Team Win](https://twrp.me/Devices/Vivo/)
- Kết quả tìm “PD1730 Android 9” có tệp ghi mã PD1730 trong tên nhưng nằm dưới danh mục VIVO V9, không có metadata đầy đủ chỉ ra khả năng cài Y85A. Bài công bố GSI Funtouch Android 9 của người phát hành mô tả nguồn gốc V9, codename `PD1730F_EX`, model vivo 1723. Chưa thấy xác nhận bản GSI này khởi động trên Y85A. [Danh mục V9](https://firmwarefix.net/index.php?a=downloads&b=folder&id=1415) · [Bài công bố của người làm bản GSI](https://t.me/s/nippongsi?before=534)
- Video của dịch vụ thực hiện chuyển ROM sang Global có tiêu đề ghi rõ Y85A PD1730 và Android 8.1. Một dịch vụ khác quảng cáo chuyển Global, Play Store trên `PD1730_A_1.12.3` nhưng không nêu lên Android 9. Đây là thông tin do bên thực hiện công bố, không phải chứng thực chính hãng. [Video chuyển Global](https://www.youtube.com/watch?v=8jJYGQ5jeYw) · [Mô tả bản chuyển Global](https://vngsmservices.com/index.php?a=articles&b=article&id=39)
- Báo cáo lỗi Lawnchair từ người dùng trên đúng Y85 PD1730 đưa fingerprint bản Android 8.1.0 (API 27). Nghiên cứu Sensors năm 2023 trực tiếp thử thiết bị Vivo Y85a và ghi Android 8 trong bảng cấu hình. Hai kết quả này xác nhận các máy đã thử, không đủ để xác định trần OTA của toàn bộ dòng máy. [Lawnchair](https://github.com/lawnchairlauncher/lawnchair/issues/6225) · [Sensors, Bảng 3](https://www.mdpi.com/1424-8220/23/21/8680)

### Inferences

- Chuyển ROM sang Global hay bổ sung Play Store không giải quyết ngưỡng Android 9 nếu hệ điều hành vẫn là 8.1.
- Cây biên dịch TWRP là dấu vết kỹ thuật cho đúng phần cứng, nhưng không cho thấy bản recovery hoạt động, bootloader của máy hỗ trợ mở khóa, hoặc có bản Android 9 chạy được.
- Tên tệp rút gọn PD1730 không đủ xác nhận khả năng tương thích nếu biến thể đầy đủ trong bản phát hành là PD1730F_EX.

### Gaps

- Chưa thấy file ROM, repo phát hành, log khởi động, hay xác nhận của người thử có fingerprint đầy đủ cho Android 9 trở lên trên đúng PD1730.
- Chưa xác minh trực tiếp các tệp nhánh 5.13.x do kho bên thứ ba nêu, không suy số nhánh firmware thành phiên bản Android. Không cài hay tải ROM xuống.

## Kể cả khi nâng Android, Y85A đã đạt yêu cầu TFT Mobile chưa?

### Takeaway

Chưa xác nhận. Riot nêu thêm hệ điều hành 64-bit, RAM 4 GB, OpenGL từ 3.2, CPU tám nhân từ 1.7 GHz và GPU từ 700 MHz. Giới hạn GPU tham chiếu 600 MHz trên nền Snapdragon 450 là điểm bất lợi độc lập với phiên bản Android.

### Cited Findings

- Bảng thông số tối thiểu hiện hành của Riot ghi Android 9 trở lên, hệ điều hành 64-bit, RAM 4 GB, CPU tám nhân 1.7 GHz, GPU 700 MHz, và OpenGL 3.2+. Bài thông báo Set 18 diễn đạt API đồ họa là Vulkan hoặc OpenGL 3.2+, nên nên dẫn cả hai thay vì đồng nhất API với xung GPU. [Riot, bảng tối thiểu Android](https://support.riotgames.com/en-us/tft/gameplay/mobile-specs-android) · [Riot, chi tiết TFT Mobile](https://teamfighttactics.leagueoflegends.com/en-au/news/game-updates/teamfight-tactics-mobile-details/)
- Vivo ghi Y85A dùng Snapdragon 450 tám nhân 1.8 GHz và RAM danh nghĩa 4 GB. Qualcomm xác nhận CPU 64-bit và Adreno 506. Cây TWRP đúng mẫu dùng arm64-v8a với ARM 32-bit phụ, có giá trị tham chiếu nhưng chưa thay được đọc ABI thực tế của máy đang sở hữu. [Vivo](https://www.vivo.com.cn/vivo/param/y85) · [Qualcomm](https://www.qualcomm.com/smartphones/products/4-series/snapdragon-450-mobile-platform) · [BoardConfig](https://github.com/bdygito/PD1730_device/blob/main/BoardConfig.mk)
- Linux upstream khai báo bảng xung GPU của SDM450 bằng cách bỏ mức 650 MHz của msm8953 và thêm mức 600 MHz. Tác giả bản vá nêu trần 600 MHz của SDM450. [Mã Linux upstream](https://github.com/torvalds/linux/blob/master/arch/arm64/boot/dts/qcom/sdm450.dtsi#L7-L14) · [Bản vá Linux](https://lkml.iu.edu/2401.3/02925.html)
- Bảng kiểm thử ncnn của Tencent ghi mẫu Vivo Y85A có Adreno 506, Vulkan 1.0.61, trình điều khiển 2.944.3349, chạy được một trong ba mô hình thử. Kết quả đó chỉ xác nhận một triển khai Vulkan có mặt trên mẫu thử. [Tencent ncnn](https://github.com/Tencent/ncnn/wiki/vulkan-conformance-test)

### Inferences

- So sánh dữ liệu nền SDM450 với Riot cho thấy 600 MHz thấp hơn 700 MHz của bảng tối thiểu, ngay cả nếu tìm được hệ điều hành mới. Không suy ra Riot chặn cài đặt bằng xung GPU, cũng không coi đây là phép đo trực tiếp trên điện thoại.
- CPU 64-bit không đủ để tự kết luận mọi firmware của máy có Android userspace 64-bit. Chuyển Global và cài CH Play không thay cho đối chiếu phiên bản Android, ABI và khả năng đồ họa.

### Gaps

- Chưa đo xung GPU, ABI userspace hoặc API đồ họa trên thiết bị của người dùng.
- Chưa có thử nghiệm cài hoặc khởi động TFT Mobile trên đúng Y85A sau khi nâng Android.
