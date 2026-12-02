# Technical decisions

## 2026-12-02 — Publish current TFT project work

- **Scope:** Publish the reviewed working tree in the `tft-coach` checkout to `defu2005/TFT`.
- **Decision:** Commit the project source, documentation, reports, and research notes to the existing `codex/ram-region-errors` branch, then push that branch. Keep `.codex/config.toml` and `.codex-attachments/` local because they are Codex workstation configuration and an app attachment, not project source.
- **Reason:** The current checkout already tracks the same remote branch, and its local `HEAD` matches the remote tip. Updating it preserves the current work's history without rewriting or replacing another branch.
- **Alternatives considered:** Create a second branch from the current branch; this would duplicate the same workstream. Start a new branch from `master`; this could separate the current working changes from their existing branch history.
- **Evidence:** `git ls-remote --heads origin codex/ram-region-errors` returned `ff797df13574960cea2bebe7cfa9e6e8255a86e7`, matching local `HEAD`. Changes to be published are captured in the accompanying commit on this branch.

## 2026-11-27 — Local USB mirroring setup

- **Scope:** TFT mobile capture workstation setup on Windows x64.
- **Decision:** Use official, portable scrcpy and Android SDK Platform Tools archives in `%LOCALAPPDATA%\Programs\tft-mobile-capture`, keeping binaries and device identifiers outside Git and avoiding administrator installation where possible.
- **Reason:** This provides a reversible per-user setup and follows the requested official sources. The downloaded scrcpy v5.0.1 Windows x64 archive SHA-256 matches Genymobile's published value (`b12a2c4ee8be317422451fc7dcf8ee20a71b5ea7ef9ad73ddd825a25316227a5`). Platform Tools v37.0.3 runs successfully. Windows Application Control blocked execution of `scrcpy.exe`, so no live preview or capture has been produced yet; do not weaken that policy as part of this setup.
- **Alternatives considered:** WinGet/package-manager installation (may require elevated or policy-managed installation); bundling tools or capture files in the repository (would add machine-specific binaries or device-derived data to Git).
- **Evidence:** [Genymobile Windows instructions](https://github.com/Genymobile/scrcpy/blob/master/doc/windows.md), [Android Platform Tools](https://developer.android.com/tools/releases/platform-tools). Local verification: `adb version` reports 37.0.3; `adb devices -l` reported one authorized USB device. Executing scrcpy was denied by Windows Application Control.

### 2026-11-27 — USB mirroring verified

- **Scope:** Update to the local USB mirroring setup above. This supersedes its initial execution status.
- **Decision and reason:** Retain the verified portable release and use the single authorized USB device with control and audio disabled. The user turned off Smart App Control after Windows Code Integrity identified it as the policy blocking the unsigned executable.
- **Evidence:** scrcpy opened a desktop window and rendered a 1088 × 2400 texture. The FPS counter reached 45 after the phone woke. The preview produced no clip.

## 2026-11-27 — Thử snapshot RAM tổng hợp và chuẩn bị OCR mobile

- **Phạm vi:** Checkout `013450a` trên laptop Windows x64. Đây là dữ liệu tổng hợp. Chương trình mẫu chỉ đọc và xuất vùng `bytearray` do chính nó cấp phát.
- **Quyết định:** Dùng chương trình Python cục bộ và ZIP/DEFLATE, lưu chương trình và toàn bộ bằng chứng ngoài repo. Ưu tiên dùng `memory_lab.cpp` và lệnh archive/restore của `collect.py`, nhưng cả hai file đều thiếu trong checkout này. Phép đo này không kiểm định collector C++ hoặc hiệu năng trên Redmi.
- **Lệnh:** `python "$artifactDir\memory_lab.py"`. Script ghi 60 snapshot, mỗi mẫu 65.536 byte, với lịch 20 ms/mẫu. Script mở lại bản gốc và bản phục hồi để đối chiếu từng byte và SHA-256 với fixture có chỉ số nhúng trong dữ liệu. Mẫu trễ là mẫu ghi xong sau hạn 20 ms kể từ mốc đã lên lịch.
- **Kết quả RAM:** 60/60 khớp, 0 lỗi, 0 trễ, tổng 3.932.160 byte. Thời gian mở/ghi/đóng file cộng dồn 94,163 ms, trung vị 1,089 ms, tối đa 14,386 ms. ZIP 10.491 byte, tạo trong 2.000,668 ms. Khôi phục và kiểm tra CRC trong 138,956 ms. SHA-256 toàn bộ ZIP là `0d26ac952d49e51efc3773af81e87c4ba17a7572c3732c9d1134cca36961c807`. Đây là thời gian ghi file qua API của hệ điều hành. Script không yêu cầu flush xuống đĩa vật lý.
- **Bằng chứng RAM:** `%LOCALAPPDATA%\tft-capture-evidence\20261127-164702-624\memory-evidence.json` chứa chỉ số và ba checksum cho từng mẫu. Thư mục cũng giữ mã nguồn, ZIP, snapshot gốc và snapshot khôi phục.
- **Chuẩn bị màn hình:** Cửa sổ scrcpy vẫn mở. `ffprobe -version` chạy được (9.1). `python scripts/hud-reader.py --help` chạy được và có chế độ `--video`. Thiếu `tools/mobile-capture/analyze_video.py`; hồ sơ HUD mobile cần kiểm tra trên clip thật. Chưa thu clip hoặc chạy OCR trên footage TFT vì đang chờ xác nhận được phép ghi.
- **OCR, lỗi chuẩn bị:** `winget install --exact --id UB-Mannheim.TesseractOCR --scope user --silent --accept-package-agreements --accept-source-agreements --disable-interactivity` trả về “No applicable installer found”. Lần thử cài bằng bộ cài UB Mannheim vào thư mục người dùng bị chính sách thực thi của công cụ chặn trước khi chạy lệnh. Chưa có Tesseract dùng được.
- **Nhánh làm việc:** Tạo nhánh local `codex/ram` từ `origin/master` ở `013450a`. Lệnh `git ls-remote --heads origin` liệt kê 20 đầu nhánh. Không có nhánh RAM trên remote đó. Chuyển nhánh bằng `git switch -c codex/ram origin/master` giữ lại các sửa đổi chưa commit.
- **Đồng bộ nhánh:** `git fetch --all --filter=blob:none --no-tags` cập nhật 20/20 đầu nhánh từ `origin`, đối chiếu commit bằng `git ls-remote --heads origin`. `git log --all -- tools/mobile-capture` vẫn không tìm thấy lịch sử thư mục collector.

## 2026-11-27 — Đưa chương trình snapshot RAM tổng hợp vào repo

- **Phạm vi và quyết định:** Trên nhánh `codex/ram` (base `013450a`), thêm [memory_lab.py](../tools/mobile-capture/memory_lab.py) dùng thư viện chuẩn Python 3.11+. Mục này thay thế quyết định giữ mã mẫu ngoài repo ở mục trước. Snapshot, bản phục hồi và báo cáo vẫn lưu ngoài Git. Đọc trực tiếp buffer tự cấp phát để giới hạn phép đo vào dữ liệu tổng hợp. Dùng fixture SHAKE-256 cố định theo số mẫu để tái tạo dữ liệu đối chiếu, thay cho fixture lặp một byte của bản thử trước.
- **Lệnh:** `python tools/mobile-capture/memory_lab.py run "$out"`, sau đó `python tools/mobile-capture/memory_lab.py analyze "$out" > "$out\reanalysis.json"`. Chọn `$out` là thư mục mới ngoài repo. Lần chạy dùng 60 mẫu, mỗi mẫu 65.536 byte, chu kỳ 20 ms. `run` ghi file, tạo ZIP, khôi phục và kiểm CRC khi đọc ZIP. `analyze` tái tạo fixture, kiểm từng byte và SHA-256 của snapshot gốc và bản phục hồi, rồi kiểm SHA-256 của ZIP.
- **Kết quả:** 60/60 mẫu khớp, 0 lỗi, 0 trễ, 3.932.160 byte. Thời gian mở/ghi/đóng file cộng dồn 82,650 ms, trung vị 1,272 ms, tối đa 4,395 ms. ZIP 3.939.142 byte, tạo trong 1.397,550 ms. Khôi phục và kiểm CRC trong 125,081 ms. SHA-256 ZIP `fcd1e159592bee0e6215977861010cbaf7f6609982d312ef17ceb3805bb4a043`. Hai lần phân tích cho cùng kết quả. Thời gian ghi không bao gồm flush bắt buộc xuống đĩa.
- **Bằng chứng:** `%LOCALAPPDATA%\tft-capture-evidence\repo-ram-20261127-165124-083\memory-evidence.json` và `reanalysis.json`.

## 2026-11-27 — Chuyển thử nghiệm RAM sang máy phát triển

- **Phạm vi:** Thử nghiệm RAM trên laptop Windows của dự án. [Chương trình mẫu](../tools/mobile-capture/memory_lab.py) hiện chỉ đọc vùng nhớ do chính nó cấp phát. Snapshot và báo cáo lưu ngoài Git.
- **Quyết định và lý do:** Dùng máy phát triển làm môi trường thử RAM theo chỉ định của người dùng. Quyết định này thay thế phương án Alibaba Cloud Phone trong gói bàn giao.
- **Redmi và ADB:** Có thể dùng ADB qua USB với quyền gỡ lỗi hiện tại. Chưa cấp phép root. Quy trình dùng HyperOS gốc và bootloader khóa. Quay màn hình cần xác nhận riêng của người dùng.
- **Bằng chứng hiện có:** Mục thử nghiệm ngay phía trên ghi lệnh và kết quả 60/60 snapshot tổng hợp đã được đối chiếu trên máy phát triển.

## 2026-11-27 — Pilot snapshot RAM tổng hợp trên Redmi qua USB

- **Phạm vi:** Android 15 ARM64, ADB shell UID 2000. Mẫu chỉ đọc chuỗi do tiến trình `awk` cấp phát. Đây là phép thử bổ sung cho môi trường Windows, không thay thế quyết định dùng máy phát triển làm nơi lưu và phân tích dữ liệu.
- **Quyết định:** Dùng `awk` có sẵn trên Android thay cho biên dịch mẫu native, vì máy hiện chưa có Android NDK. Laptop điều phối bằng Python. Lệnh chính: `python "$out\run-mobile.py" "$adb"`; script dùng `adb -d push`, `adb -d shell sh`, `sha256sum` trên Redmi và `adb -d pull`. Dùng thư mục riêng dưới `/data/local/tmp` và dọn hai file tạo bởi lần chạy sau khi tải xong.
- **Kết quả:** 60/60 mẫu 64 KiB khớp từng byte và SHA-256 với fixture dựng lại trên laptop. 0 mẫu thiếu, 0 lỗi nội dung. Tổng 3.932.160 byte. Tạo và ghi tuần tự trên Redmi 136,24 ms; kéo file qua ADB 159,52 ms. Không có lịch lấy mẫu cố định trong lượt này nên không đo mẫu trễ. SHA-256 toàn file trên Redmi và laptop đều là `78c2bb7348a6f867338ca509bf6411485f53cfa6a98096fad00820855b1fc26b`.
- **Bằng chứng:** `%LOCALAPPDATA%\tft-capture-evidence\mobile-ram-20261127-165745-821\mobile-evidence.json` lưu lệnh và đối chiếu từng mẫu. Snapshot tổng hợp cùng script của lượt chạy nằm cạnh báo cáo, ngoài Git.

## 2026-11-27 — Đo mức sử dụng RAM của TFT Mobile

- **Phạm vi và quyết định:** Đo tiến trình chính của TFT Mobile VN trên Redmi bằng thống kê hệ điều hành. ADB qua USB với quyền gỡ lỗi hiện có. Đây là phép đo dung lượng RAM, không chứa nội dung RAM hay dữ liệu trạng thái trận.
- **Lệnh và kết quả:** `adb -d shell dumpsys meminfo com.riotgames.league.teamfighttacticsvn` trả về một mẫu. TOTAL PSS 1.266.208 KiB, TOTAL RSS 1.458.204 KiB, TOTAL SWAP PSS 40 KiB. Trong cột PSS của App Summary, Native Heap 135.208 KiB, Java Heap 6.836 KiB.
- **Bằng chứng:** `%LOCALAPPDATA%\tft-capture-evidence\tft-meminfo-20261127-165941-265\meminfo.txt`. Lượt này thu một mẫu, không đo theo chu kỳ.

## 2026-11-28 — Bàn phím laptop cho Redmi K40 qua WSL 2

- **Quyết định:** Dùng Ubuntu 24.04 trên WSL 2, usbipd-win 5.3.0 và scrcpy 1.25 OTG. Cách này mở cửa sổ gửi phím từ laptop trong khi màn K40 chập chờn. Phương án scrcpy OTG chạy trực tiếp trên Windows trước đó chỉ phát hiện webcam.
- **Lệnh chính:** `winget install --exact --id dorssel.usbipd-win`; trong Ubuntu cài `scrcpy` và `usbutils`. Chạy `usbipd bind --busid <BUSID>` với quyền quản trị Windows rồi `usbipd attach --wsl --busid <BUSID>`. Dùng `lsusb -d 2717:ff40` để xác nhận máy, cấp quyền tạm cho đúng node USB trong WSL rồi chạy `scrcpy --otg --window-title "Redmi K40 OTG"`. Quyền này không áp dụng trên Android.
- **Lỗi và xử lý:** Ubuntu trả 404 cho hai gói phụ thuộc từ chỉ mục cũ, khắc phục bằng `apt-get update`. usbipd yêu cầu quyền quản trị ở bước bind. scrcpy trong Ubuntu ban đầu bị từ chối truy cập node USB, xử lý bằng thay chủ sở hữu của đúng node hiện tại. Node sẽ được tạo lại khi thiết bị ngắt/kết nối.
- **Bằng chứng:** Ubuntu thấy `2717:ff40`, scrcpy nhận `Xiaomi Redmi K40 Gaming`, và Windows thấy cửa sổ `Redmi K40 OTG (Ubuntu-24.04)`. Cửa sổ được để mở. Chưa xác nhận nhập phím thành công ở màn khóa. OTG không chiếu hình và Windows tạm nhường MTP trong khi USB được gắn vào WSL.

## 2026-11-28 — Thử một nét trên K40 qua Android Open Accessory

- **Quyết định:** Dùng Android Open Accessory v2 để gửi một nét liên tục qua USB theo yêu cầu của chủ máy, vì chế độ điều khiển cửa sổ chỉ hỗ trợ kéo từng đoạn thẳng. Dùng tọa độ tham chiếu từ firmware K40. Thứ tự hình không được lưu trong mã hay tài liệu.
- **Xử lý kết nối:** WSL bị kẹt ở lớp USB. Sau khi người dùng đồng ý, khởi động lại WSL, nối lại đúng K40 và xác minh thiết bị trả về giao thức AOA phiên bản 2. Hermes và PostgreSQL đã chạy trở lại sau khi WSL khởi động.
- **Kết quả:** Bộ gửi đã hoàn tất một nét liền qua USB. AOA không cung cấp hình ảnh hoặc trạng thái khóa nên chưa xác minh mở khóa. Đã mở lại cửa sổ OTG cho người dùng. [Giao thức Android Open Accessory](https://source.android.com/docs/core/interaction/accessories/aoa2)

## 2026-11-29 — Khả năng nâng Android cho Vivo Y85A

- **Phạm vi:** Vivo Y85A nội địa `PD1730`, firmware `PD1730_A_1.11.19`, Android 8.1 và USB hiện chỉ sạc.
- **Quyết định và lý do:** Giữ firmware hiện tại. Các bản mới hơn xác minh được vẫn chạy Android 8.1. Chưa xác minh gói Android 9 do Vivo ký hoặc ROM cộng đồng khởi động đúng PD1730. Thông số GPU tham chiếu của Snapdragon 450 còn dưới mức Riot công bố.
- **Phương án và bằng chứng:** Ưu tiên đọc Treble, VNDK và ABI trên máy hoặc thử chiếu màn hình qua Wi‑Fi. Nếu dùng Sunshine và Moonlight, footage thuộc bản PC. [Báo cáo nghiên cứu](../reports/N%C3%A2ng%20Android%20cho%20Vivo%20Y85A.md) lưu nguồn và các giới hạn kiểm chứng.

## 2026-11-29 — Đo RAM TFT Mobile trên điện thoại chính

- **Phạm vi và cách đo:** Redmi Note 15 Pro, Android 15, TFT Mobile VN. Dùng quyền ADB USB hiện có để lấy thống kê bộ nhớ của cùng một tiến trình chính bằng `adb -d shell dumpsys meminfo com.riotgames.league.teamfighttacticsvn`. Chu kỳ 1.000 ms. Mẫu trễ nếu lệnh hoàn tất sau mốc bắt đầu dự kiến của chu kỳ tiếp theo.
- **Kết quả:** 15/15 mẫu hợp lệ trong 14,663 giây, 0 mẫu rớt, 0 mẫu trễ. PSS 1.246.183–1.253.395 KiB. RSS 1.435.108–1.442.320 KiB. Lệnh chậm nhất 643 ms.
- **Giới hạn:** Kiểm tra `adb -d shell run-as com.riotgames.league.teamfighttacticsvn id` trả về `package not debuggable`. Dữ liệu thu được là thống kê RAM của Android. Chưa thu byte RAM hay trạng thái trận. Giữ cấu hình root và bootloader hiện tại.
- **Bằng chứng:** `%LOCALAPPDATA%\tft-capture-evidence\tft-ram-20261129-011712-182` chứa 15 đầu ra gốc, `summary.json` và `samples.csv`. SHA-256 của CSV đã đối chiếu là `7225532195484fa3a7282153f242011fa589bfb2fe8070092038cfa80fa9f7ef`.

## 2026-11-29 — Kiểm tra lại đường truy cập Redmi K40 Gaming

- **Phạm vi:** Chẩn đoán kết nối từ laptop khi màn hình và các nút vật lý của K40 bị hỏng. Chỉ đọc trạng thái kết nối.
- **Bằng chứng:** `Get-PnpDevice -PresentOnly` thấy giao diện MTP USB với dịch vụ `WUDFWpdMtp` và mã lỗi 0. `adb devices -l` và `fastboot devices` đều không liệt kê thiết bị. `adb mdns services` không thấy dịch vụ ADB được công bố trên mạng cục bộ.
- **Quyết định:** Dùng đường ADB chuẩn sau khi có thể bật Gỡ lỗi USB và xác nhận laptop trên K40. OTG đã gửi được thao tác trong lượt trước nhưng không truyền hình. Khôi phục cài đặt gốc không giải quyết được việc nhìn màn hình để cấp quyền và có thể yêu cầu xác minh tài khoản sau khi xóa. [Tài liệu ADB](https://developer.android.com/tools/adb) · [scrcpy OTG](https://github.com/Genymobile/scrcpy/blob/master/doc/otg.md) · [Hướng dẫn Xiaomi](https://www.mi.com/global/support/faq/details/KA-07085/)

## 2026-11-29 — Đánh thức và nhập hình mở khóa trên Redmi K40 Gaming

- **Phạm vi:** K40 qua USB và Android Open Accessory v2. Dùng đúng hình đã được chủ máy cung cấp, nhập một lần theo tọa độ tham chiếu của K40. Hình không lưu trong repo.
- **Lệnh và kết quả:** scrcpy OTG trên Windows không liệt kê K40. Gắn riêng thiết bị đã chia sẻ vào Ubuntu bằng `usbipd attach --wsl Ubuntu-24.04 --busid <BUSID>`. Bộ gửi xác nhận AOA v2 rồi chạy chế độ `send-once`. Phím đánh thức, nét vuốt lên và nét liền được gửi theo thứ tự yêu cầu. USB vẫn gắn với WSL.
- **Giới hạn xác minh:** AOA không phản hồi nội dung màn hình hay kết quả mở khóa. Phép hỏi số vùng lưu trữ MTP bị quá thời gian cả trước lẫn sau thao tác, nên chưa xác nhận trạng thái khóa. [Giao thức Android Open Accessory](https://source.android.com/docs/core/interaction/accessories/aoa2)
- **Thử lại:** AOA v2 vẫn hoạt động. Đã gửi lại một lần theo thứ tự đánh thức, vuốt lên và nhập nét liền. Phép kiểm tra MTP vẫn quá thời gian.
- **Thử hai lần Enter:** Gửi phím đánh thức, hai lần Enter riêng biệt rồi một nét liền qua AOA v2. Phép kiểm tra MTP quá thời gian.

## 2026-11-29 — Đối chiếu khả năng chuyển màn Vivo Y85A sang K40 Gaming

- **Phạm vi và bằng chứng:** Xiaomi khai báo panel K40 Gaming trong nhánh `ares-r-oss` bằng cấu hình `k10_42_02_0a_dsc_cmd` tại cổng DSI. Vivo công bố Y85A dùng IPS in-cell 1080 × 2280. Chưa xác minh được sơ đồ chân và bộ lệnh khởi tạo panel Vivo. [Mã nguồn Xiaomi](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/ares-r-oss/arch/arm64/boot/dts/mediatek/ares-mt6893.dtsi) · [Thông số Vivo](https://www.vivo.com.cn/vivo/param/y85)
- **Kết luận:** Chưa đủ dữ liệu để đề xuất cáp đổi chân. Có thể nghiên cứu cầu nối DSI chủ động, nhưng phải xác minh cấu hình DSC, điều khiển panel và mạch cấp nguồn trước khi thử. [Thiết kế tham chiếu Lattice](https://www.latticesemi.com/en/Products/DesignSoftwareAndIP/IntellectualProperty/IPCore/IPCores04/1Inputto1OutputMIPIDSIDisplayInterfaceBridge?ActiveTab=User+Manual)

## 2026-11-29 — Kết quả Treble Info trực tiếp trên Vivo Y85A

- **Phép kiểm tra:** Người dùng cài Thông tin Treble của Hackintosh Five qua F-Droid. Quan sát màn chính và tab Chi tiết qua AnyDesk trên Vivo Y85A PD1730, Android 8.1, firmware PD1730_A_1.11.19 theo thông tin máy đã xác nhận trước đó.
- **Kết quả:** Treble không hỗ trợ, System-as-Root đã vô hiệu hóa, Nâng cấp liền mạch và Phân vùng động không hỗ trợ, CPU ARM64 và Binder 64-bit.
- **Quyết định:** Dừng hướng GSI tiêu chuẩn trên firmware hiện tại. Cập nhật đánh giá trong mục nghiên cứu Y85A phía trên, vốn để mở hướng GSI cho tới khi đọc được thông số. Hướng nâng Android còn lại là gói chính hãng hoặc ROM riêng đã xác minh đúng PD1730. Chưa có ảnh hệ thống được cài thử. [Điều kiện GSI của Google](https://developer.android.com/topic/generic-system-image/)

## 2026-11-29 — Cài Android mới không USB trên Vivo Y85A

- **Phạm vi:** Vivo Y85A nội địa `PD1730` chạy Android 8.1 `PD1730_A_1.11.19`. Phép thử Treble Info trực tiếp đã báo không hỗ trợ.
- **Quyết định và lý do:** Chỉ xem xét cài cục bộ hoặc qua Recovery nếu xác minh được gói chính hãng Android 9+ đúng `PD1730` và phù hợp đường nâng cấp. Vivo hướng dẫn cài từ bộ nhớ trong hoặc microSD với gói đúng máy. Chưa xác minh được gói Android 9+ hoặc custom recovery đã khởi động trên đúng thiết bị. Gói `5.13.18` chỉ là manh mối từ danh mục bên thứ ba. Không thay đổi firmware trong đợt nghiên cứu này.
- **Phương án và bằng chứng:** Recovery gốc có thể hỗ trợ khôi phục qua Wi-Fi tùy mẫu, còn cài ZIP ROM tùy chỉnh từ thẻ cần custom recovery tương thích đã hoạt động. [Hướng dẫn Vivo Trung Quốc](https://www.vivo.com.cn/service/static/cloud-service) · [Điều kiện chữ ký gói OTA](https://source.android.com/docs/core/ota/sign_builds#signatures-and-sideloading) · [Báo cáo nghiên cứu](../reports/ROM%20Vivo%20Y85A%20kh%C3%B4ng%20USB.md)

## 2026-11-29 — Hướng vận hành Redmi K40 Gaming không màn

- **Kiểm tra:** Khi màn đã tháo, Windows thấy K40 qua giao diện MTP với trạng thái OK. ADB USB, Fastboot và dò ADB qua Wi-Fi chưa thấy thiết bị. Một lượt xác nhận AOA v2 thành công nhưng liên kết USB qua WSL chưa ổn định để gửi tổ hợp âm lượng.
- **Quyết định:** Ưu tiên kiểm tra phản hồi loa và TalkBack trước khi cân nhắc xóa dữ liệu. Xiaomi công bố hỗ trợ bật TalkBack qua XiaoAi và có phím tắt ở màn hình thiết lập. Chưa xác minh các cách đó hoạt động trên K40 này. Xóa từ xa vẫn cần thiết lập ban đầu sau khi khởi động. Hướng phần cứng không cần màn gồm kiểm tra cáp phím âm lượng riêng hoặc dùng thiết bị lab giả lập đầu nhận DSI tại cổng panel. Chưa thử reset hoặc giả lập panel. [Trợ năng Xiaomi](https://accessibility.mi.com/mobile) · [Driver màn hình K40 Gaming](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/ares-r-oss/drivers/gpu/drm/panel/panel-k10-42-02-0a-dsc-cmd.c) · [Thiết bị giả lập DSI](https://www.teledynelecroy.com/protocolanalyzer/envision-x14)

## 2026-11-29 — Phương án OTG trực tiếp trên Windows cho Redmi K40 Gaming

- **Kiểm tra:** Windows thấy đúng K40 ở USB VID/PID 2717:FF40 với giao diện MTP. scrcpy 5.0.1 chạy OTG trực tiếp báo không tìm thấy thiết bị. Chuyển USB sang WSL ở các lượt trước gây mất kết nối.
- **Phương án:** Thử WinUSB trên đúng thiết bị K40 rồi kiểm tra lại scrcpy OTG ở chế độ chỉ bàn phím. WinUSB có thể tạm thay giao diện MTP của K40. Đã tải Zadig 2.9 từ dự án chính thức và xác minh chữ ký Akeo Consulting, chưa thay driver. [FAQ scrcpy](https://github.com/Genymobile/scrcpy/blob/master/FAQ.md#otg-issues-on-windows) · [libusb trên Windows](https://github.com/libusb/libusb/wiki/Windows) · [Zadig](https://zadig.akeo.ie/)
- **Kết quả thử trên Windows:** Sau khi người dùng đổi driver, Windows nhận K40 qua WinUSB với mã lỗi 0. Dùng libusb đi kèm scrcpy để xác minh AOA v2 và gửi đúng một tổ hợp Alt + Mũi tên phải, sau đó nhả phím. USB xác nhận truyền thành công. Chưa có xác nhận TalkBack phát âm thanh.

## 2026-11-29 — Kiểm tra đường phát âm thanh của Redmi K40 Gaming

- **Phạm vi và kết quả:** K40 đã nhận phím TalkBack qua WinUSB, nhưng người dùng không nghe tiếng đọc. Windows liệt kê đúng một nguồn Bluetooth A2DP đã ghép cho K40. Thử mở kết nối bằng AudioPlaybackConnection, nhưng thao tác hết thời gian chờ và chưa thiết lập được đường âm thanh qua laptop.
- **Quyết định:** Dùng phép phát chuông độc lập qua Find Device hoặc gọi tới SIM để phân biệt vấn đề đầu ra âm thanh với việc chưa bật TalkBack. Chưa xác minh cụm loa trên bo sau khi tháo màn. [API nhận âm thanh Bluetooth của Windows](https://learn.microsoft.com/en-us/windows/apps/develop/media-playback/enable-remote-audio-playback) · [Google Find Hub](https://support.google.com/accounts/answer/6160491)

## 2026-11-29 — K40 ngắt USB sau truy vấn AOA

- **Phép thử:** Windows thấy một K40 qua WinUSB. Gửi đúng một truy vấn phiên bản AOA qua libusb trên Windows. Điện thoại trả AOA v2 và lệnh thoát mã 0. Sau khoảng 3 giây, Windows không còn liệt kê K40. Không gửi phím HID hay chuyển USB sang WSL trong lần thử này.
- **Đánh giá:** Quan sát cho thấy kết nối mất sau truy vấn, nhưng chưa xác định truy vấn gây rớt, hay kết nối đã chập chờn. Tạm dừng gửi phím. Nếu cần khoanh vùng tiếp, đối chiếu kết nối khi để yên và với driver MTP ban đầu trước khi thử lại OTG.

## 2026-11-29 — Khôi phục MTP và theo dõi kết nối K40

- **Thay đổi:** Xác minh gói libwdi `oem75.inf` chỉ gắn với K40, sau đó gỡ bằng `pnputil /delete-driver oem75.inf /uninstall`. Lệnh trả mã 0. Windows nhận lại K40 dưới tên MTP USB Device, lớp WPD, trạng thái OK.
- **Điều kiện và kết quả:** Giữ cùng cáp và cổng theo phép thử. Chỉ đọc trạng thái PnP trong 36,6 giây. K40 hiện ở 9 mẫu và vắng ở 12 mẫu. Không gửi phím, truy vấn AOA hay chuyển sang WSL. Kết nối vẫn chập chờn sau khi khôi phục MTP. Nguyên nhân cụ thể chưa xác định.

## 2026-11-29 — Driver Fastboot cho Redmi K40 Gaming

- Windows báo Code 28 cho giao diện Fastboot. Chọn driver Google từ [Microsoft Update Catalog](https://www.catalog.update.microsoft.com/ScopedViewInline.aspx?updateid=76f2c233-6100-4a64-8bee-113c2da0991d) vì INF x64 khớp mã phần cứng và chữ ký catalog hợp lệ. Gói Google USB r13 đã kiểm tra thiếu mục khớp.
- Chạy `pnputil /add-driver android_winusb.inf /install` với quyền quản trị, mã thoát 0. Windows nhận Android Bootloader Interface ở trạng thái OK. `fastboot devices` thấy một máy. `fastboot getvar product` trả về `ares` và `fastboot getvar unlocked` trả về `yes`.

## 2026-11-29 — Chuẩn bị bản Android thử nghiệm cho K40 Gaming

- Dùng cấu hình LineageOS userdebug cho ares, thêm khóa ADB công khai của laptop vào cấu hình sản phẩm trong checkout cục bộ ngoài repo. Kiểm tra hai bản khóa có cùng SHA-256 và Git bỏ qua file khóa. [Mã nguồn thiết bị](https://github.com/xiaomi-mt6893-dev/device_xiaomi_ares/tree/020e752d559fc14c63ac21df35526bbc6227cd3c)
- Kiểm tra trước khi build cho thấy ổ C chứa cả đĩa ảo WSL chỉ còn 99,6 GiB. Máy có 15,6 GiB RAM, WSL nhận 7,6 GiB. Chưa đồng bộ toàn bộ mã nguồn, biên dịch, flash hay thử scrcpy. [Cấu hình máy build tham khảo của AOSP](https://source.android.com/docs/setup/start/requirements)

## 2026-11-29 — LineageOS 21 tùy biến cho K40 Gaming không màn

- Tải OTA ngày 06/08/2024, đối chiếu SHA-256 `80723c69d557caa77b7eb5ec28a14845b709a5ca5c5e4fa1c4555398b8c3b8ef` và hash payload. Metadata cho phép `ares,aresin`. [Gói phát hành](https://sourceforge.net/projects/aresin/files/lineage-21.0-20240806-UNOFFICIAL-ares.zip/download)
- Tạo image cài sạch với khóa ADB công khai của laptop. Kiểm tra khóa với `adb pubkey`, sửa cấu hình xác thực ở cả system và vendor, kiểm tra hệ thống tệp, tạo lại metadata AVB và kiểm tra toàn bộ chuỗi với `avbtool verify_image`. Bộ 9 image, SHA256SUMS và avb-verify.txt nằm ngoài Git tại `%LOCALAPPDATA%/tft-rom-lab/ares-21-lab-20240806/`.
- `fastboot reboot fastboot` vào được fastbootd. Hai fingerprint trên K40 cùng báo MIUI V14.0.5.0.TKJINXM. Mã bootloader và modem khớp gói firmware MIUI India tương ứng. Android đích tham chiếu V816.0.2.0.TKJINXM; DTB và DTBO trùng với bản trích từ nền đó. Chưa xác minh được firmware MIUI hiện tại chạy được với ROM mới. Gói OTA không cung cấp bootloader/modem. Đã trở về bootloader, slot a. Chưa flash, wipe hay thử scrcpy. [Nguồn DTB/DTBO](https://github.com/xiaomi-mt6893-dev/android_kernel_xiaomi_ares-prebuilt/commit/bc89b08ad6)

## 2026-11-29 — Flash sạch LineageOS 21 trên K40 Gaming không màn

- Xác minh chín SHA-256 của bộ image cục bộ và kích thước từng đích firmware. Ghi 16 image nền OS1.0.2.0.TKJINXM bằng fastbootd vào slot a. Dùng tên preloader_raw_a do fastbootd cung cấp. Chỉ cập nhật slot đang chạy để giữ slot b ngoài lượt ghi.
- Ghi product_a, system_ext_a, vendor_a, system_a, dtbo_a, boot_a và ba vbmeta của slot a. Fastboot báo OKAY ở các lần ghi. Lệnh fastboot -w đã xóa và định dạng userdata, metadata. Máy không có phân vùng cache riêng. Sau khi chọn lại slot a và khởi động bootloader, đã đọc được hậu tố bootloader 20240325100942 và modem V3.P2 của firmware mới.
- Khởi động Android để kiểm tra ADB lần đầu. Log lệnh Fastboot cục bộ nằm ở %LOCALAPPDATA%/tft-rom-lab/flash-results.txt, bộ image và SHA256SUMS ở %LOCALAPPDATA%/tft-rom-lab/ares-21-lab-20240806/.
- Kết quả lần khởi động đầu không màn: theo dõi ADB khoảng 7 phút 30 giây từ 15:09, không có thiết bị. scrcpy 5.0.1 thử màn hình ảo 1280×720, báo Could not find any ADB device. Chưa xác nhận Android khởi động xong. Phải dùng phím cứng để quay về Fastboot nếu USB tiếp tục vắng.
- Lần chẩn đoán sau khi bấm phím: bootloader nhận ares, slot a successful=yes, unbootable=no, retry-count=6. Recovery fastbootd mới xuất hiện với USB 18D1:4EE0, Code 28. Cài INF Google USB r13 khớp mã, pnputil trả 0. Fastbootd trả is-userspace=yes, version-os=14, slot a và fingerprint bản đích. Sau reboot về Android, 28 lần lấy mẫu chưa thấy ADB. Chưa có hình scrcpy.

## 2026-11-29 — Điều tra USB ADB trên K40 Gaming sau khi cài LineageOS

- ROM tùy biến giữ xác thực ADB bằng khóa laptop. Trong cấu hình gốc, nhánh ADB chung dùng sys.usb.controller, còn MediaTek cấu hình vendor.usb.controller=musb-hdrc và có điều kiện ro.boot.atm. Chưa có log từ Android xác nhận trigger nào chạy.
- Bản thử thứ hai bổ sung tên controller dự phòng cho ADB USB, đặt VID/PID ADB có driver Google và chọn ADB sau boot_completed. Đã xác minh chuỗi AVB và hashtree. Fastbootd ghi system_a; bootloader ghi vbmeta_system_a và vbmeta_a. Gói, SHA256SUMS và avb-verify.txt lưu tại %LOCALAPPDATA%/tft-rom-lab/ares-usb-rev2/.
- Sau reboot, theo dõi bốn phút: Windows không thấy giao diện USB tương ứng và ADB không liệt kê máy. scrcpy thử màn hình ảo 1280×720 báo không thấy thiết bị ADB. Chưa xác minh sys.boot_completed trên Android; cần lấy nhật ký khởi động để phân biệt lỗi boot và lỗi USB.
- 29/11/2026: Fastboot xác nhận ares rồi nhận lệnh reboot recovery. ADB nhận trạng thái recovery, dịch vụ recovery running. Đã lưu recovery.log, dmesg, nội dung last_kmsg và danh sách pstore ngoài Git tại %LOCALAPPDATA%/tft-rom-lab/recovery-logs-20261129-155940/. Pstore trống; last_kmsg chỉ có tiêu đề RAM console. Chưa có trace lỗi của lần Android trước.
- 29/11/2026: Recovery xác nhận metadata là ext4 có thể đọc lại, đã tạo tệp baseline ngoài userdata. Đã xác minh AVB và flash system_a, vbmeta_system_a, vbmeta_a của bản ghi log. Bản thử lưu các mốc init và thuộc tính USB/ADB vào /metadata/ares-bootdiag. Fastboot đã nhận lệnh reboot. Chưa kết luận nguyên nhân trước khi thu được mốc trên máy.
- 29/11/2026 16:29: Recovery ADB trên ares hoạt động. Mount metadata chỉ đọc và lấy được early-init, init, post-fs, post-fs-udc. Lần boot normal có sys.usb.controller=musb-hdrc, persist.sys.usb.config=adb, ro.adb.secure=1. Tại post-fs, UDC trống, sys.usb.config chưa đặt, adbd chưa có trạng thái; không có bản ghi post-fs-data hoặc boot_completed. Chưa xác định tác vụ gây dừng. Pstore rỗng. Bằng chứng ngoài Git: %LOCALAPPDATA%/tft-rom-lab/bootdiag-20261129-162951/.

## 2026-11-29 — Kiểm tra late-fs trên K40 Gaming ares

- Recovery báo `ro.boot.tee_type=1`. Trong vendor của bản 20240806, dịch vụ Keymaster Beanpod có điều kiện loại 2. Hai gói firmware CN và IN có SHA-256 khác nhau cho cả tee.img, mitee.img, gz.img. Các dấu hiệu này chưa xác nhận tác vụ nào chặn mount.
- Để kiểm tra trước khi thay vendor, đã flash bản ghi mốc late-fs và các mẫu vold, kernel, bảng mount từ post-fs vào metadata. Fastboot xác nhận ghi system_a, vbmeta_system_a, vbmeta_a và nhận lệnh reboot. Lệnh lấy lại log là `python collect_bootdiag.py` trong thư mục lab cục bộ. Bản thử và SHA-256 ở `%LOCALAPPDATA%/tft-rom-lab/ares-late-diag/`. [Mã nguồn recovery mô tả hai biến thể TEE](https://github.com/pjgowtham/recovery_device_xiaomi_ares).
- Sau reboot, bộ dò đã hết 130 giây mà chưa gặp Recovery ADB hoặc Fastboot. Windows cũng chưa liệt kê giao diện USB Google, Xiaomi hay MediaTek ở lần kiểm tra. scrcpy 5.0.1 thử màn hình ảo 1280×720 báo Could not find any ADB device. Ba SHA-256 của gói đã flash khớp với bộ image đã xác minh AVB.
- 16:56, xác nhận Fastboot ares slot a và ADB Recovery. Đọc metadata chỉ đọc. Tám mẫu từ giây 7,16 tới 83,78 đều chưa thấy /data được mount. late-logcat-0 ghi vold bắt đầu fscrypt_mount_metadata_encrypted và tạo khóa mới. late-logcat-7 ghi vold chờ Keystore2, Keystore2 chờ Keymaster 4.0/default chưa đăng ký. Hướng sửa là kiểm tra tích hợp Keymaster MiTEE cho tee_type=1. Bằng chứng: %LOCALAPPDATA%/tft-rom-lab/bootdiag-20261129-165621/ares-bootdiag/.

## 2026-11-29 — Tích hợp MiTEE cho K40 Gaming ares

- Bản thử vendor cho slot a dùng HAL Keymaster MiTEE, tee-supplicant và TA từ xiaomi-mt6893-dev/vendor_xiaomi_mt6893-common (dc8d92894c446b5ada9b8e6a8f0edf89027fd8ae). Chọn theo ro.boot.tee_type=1 và log lần trước ở bootdiag-20261129-165621. Giữ thư viện libteecli.so có cùng SHA-256. Ánh xạ tee0 sang kiểu thiết bị client và teepriv0 sang kiểu TEE, dùng các domain SELinux hiện có. Fstab giữ mã hóa metadata.
- Nới phân vùng logic vendor_a để đủ chỗ chứa TA. Đã xác minh ext4, chữ ký và hashtree trước khi ghi. Fastbootd ghi đủ bốn phần vendor_a, bootloader ghi vbmeta_vendor_a và nhận reboot. Bằng chứng nằm ở %LOCALAPPDATA%/tft-rom-lab/ares-mitee-v1/ (SHA256SUMS và avb-verify.txt), nhật ký flash-results.txt.
- Kiểm chứng trên K40 không màn: mẫu late-state-1 giây 18,37 ghi /dev/block/dm-43 gắn /data dạng f2fs rw, inlinecrypt. Sau lần reboot từ Recovery, ADB USB vào đúng Android ares, sys.boot_completed=1, dev.bootcomplete=1, ro.adb.secure=1, SELinux Enforcing và tiến trình android.hardware.keymaster@4.0-service.mitee đang chạy. scrcpy tạo màn ảo 1280×720 (display 2), Cài đặt là topResumedActivity và bộ đếm ghi 26, 56, 43 fps. Cửa sổ K40-TFT mở trên Windows. Log ngoài Git ở bootdiag-20261129-170356/ares-bootdiag/ và ares-mitee-v1/scrcpy-out.txt trong thư mục lab.
- Chữa cửa sổ đen: K40 ở Dozing, client Windows cũ cho một màu đen. Bật giữ thức khi cắm USB (stay_on_while_plugged_in từ 0 thành 2) và đánh thức màn hình ảo. Dùng c2.android.avc.encoder, --hwdec=disabled, --render-driver=software, giữ chế độ chỉ xem. Cửa sổ thay thế K40-TFT 1280×720 đo được 288 màu trên mẫu 160×90; SettingsHomepageActivity ở display 3. Chưa tách riêng nguyên nhân giữa từng tầng codec và renderer. Log cục bộ: %LOCALAPPDATA%/tft-rom-lab/ares-mitee-v1/window-test.txt.
- K40-Control dùng màn hình ảo 1080×2400/440 theo wm size và wm density của display 0, cho phép chuột và bàn phím, giới hạn truyền 30 fps. Đã xác nhận cuộn bằng chuột Windows làm thay đổi danh sách About phone trên K40. Log nằm ở %LOCALAPPDATA%/tft-rom-lab/ares-mitee-v1/native-control-out.txt.
- Chiếu toàn bộ giao diện K40: scrcpy --display-id=0 --turn-screen-off --max-size=1280 với codec phần mềm. Trước đó màn hình chính chỉ một màu và hwcomposer liên tục báo failed to waitNextVsync. Sau khi tắt đầu ra panel, đã nhìn thấy trang Language của trình thiết lập LineageOS trong K40-Home. Luồng 576×1280; màn hình logic 1080×2400. Bằng chứng ở ares-mitee-v1/screenoff-out.txt trong thư mục lab.
- Chuẩn bị Google Play cho K40 chạy LineageOS 21 ARM64: đã tải MindTheGapps-14.0.0-arm64-20250203_200051.zip và đối chiếu SHA-256 6e1c3616862ce5b33e2b96074f86ae846eb1351a26a980e1ed140f8a7e7a4fd6 với checksum phát hành. Android báo user_setup_complete=1. Theo https://lineageos.github.io/lineage_wiki/gapps/ cần factory reset khi cài sau lần boot đầu. Gói ở %LOCALAPPDATA%/tft-rom-lab/downloads/; đang chờ xác nhận xóa dữ liệu cho lần cài này.
- Sau khi người dùng xác nhận, tích hợp MindTheGapps vào system, product và system_ext rồi tái tạo và xác minh AVB. Fastbootd ghi ba phân vùng logic slot a. Fastbootd -w xóa được nhưng báo raw; bootloader đã định dạng lại userdata bằng F2FS, metadata bằng ext4 và ghi vbmeta_system_a. Sau reboot, ADB Android sẵn sàng, mã hóa và SELinux Enforcing, Phonesky/GmsCore/GoogleServicesFramework hiện diện và Google SetupWizard đang ở trang Welcome. K40-Home đã mở lại và xuất hình 686 màu khi đo. Log, checksum và kết quả AVB: %LOCALAPPDATA%/tft-rom-lab/ares-gapps/.
- Hoàn tất thiết lập K40 bằng tùy chọn Vẫn bỏ qua bước tạo PIN theo yêu cầu. Bỏ qua Voice Match, Trợ lý trên màn khóa và khôi phục Seedvault. Play Store cài thành công Đấu Trường Chân Lý bản Việt Nam, versionName 18.7-6007566, installerPackageName com.android.vending. Sau khi Play Store báo chờ xử lý, mở lại ứng dụng và xác minh bản cài bằng ADB.
- K40, lần đo RAM TFT đầu tiên: mở SplashActivity của bản Play Store 18.7-6007566, đo ở MobileFREWebViewActivity bằng dumpsys meminfo. PSS 588720 KiB, RSS 797516 KiB, swap 0 KiB. run-as báo package not debuggable. Không có dữ liệu nội dung RAM trong mẫu. Bằng chứng ngoài Git: %LOCALAPPDATA%/tft-rom-lab/tft-memory-baseline-20261129-185942.txt.
- K40, đo tiếp TFT bằng dumpsys meminfo: 6 mẫu hợp lệ, 0 rớt, từ 19:02:54 đến 19:03:16. TFT giữ focus ở GameActivity xuyên suốt. Chỉ xác minh activity và bộ đếm RAM. CSV ngoài Git: %LOCALAPPDATA%/tft-rom-lab/tft-meminfo-series-20261129-190254.csv.
- 19:10, chạy lại pilot snapshot tổng hợp trên K40 Gaming ares, qua USB ADB. Dùng nguyên script run-mobile.py của pilot Redmi để đối chiếu cùng fixture; kiểm tra SKU qua getprop ro.product.device trước lệnh. Tiến trình awk tự cấp phát và ghi 60 mẫu × 64 KiB. 60/60 khớp từng byte, 0 thiếu, 0 lỗi. Tạo và ghi 224,35 ms, tải qua ADB 175,97 ms. SHA-256 thiết bị = laptop = 78c2bb7348a6f867338ca509bf6411485f53cfa6a98096fad00820855b1fc26b. Không có lịch lấy mẫu nên không đo mẫu trễ. Bằng chứng và snapshot ngoài Git tại %LOCALAPPDATA%/tft-capture-evidence/k40-mobile-ram-20261129-191006/.

## 2026-11-29 — Giao diện quản lý snapshot tổng hợp trên K40

- Chọn Python HTTP trên loopback và giao diện HTML/JS để dùng ADB có sẵn. Backend tách pilot Android và lab laptop; CLI cũ của lab laptop tiếp tục chạy. Giữ bộ đọc Windows ở luồng riêng của coach. Backend liệt kê vùng do pilot công bố và kiểm tra offset/độ dài trong buffer 64 KiB. Snapshot, lịch sử và log lưu ngoài repo.
- Kiểm thử USB trên K40 qua API: 60/60 mẫu toàn vùng, 60/60 mẫu tại offset 4096 dài 1024, 2/2 mẫu tại byte cuối. Kiểm lại SHA-256 từ file tải qua từng URL. Vùng vượt biên trả HTTP 400. CLI cũ tạo và xác minh ZIP với 3/3 mẫu.
- Bằng chứng: %LOCALAPPDATA%/tft-capture-evidence/ram-workbench/. Mã và lệnh chạy: [RAM Snapshot Lab](../tools/mobile-capture/ram-workbench/README.md).
- Sau khi người dùng bật Rooted debugging, chạy adb -d root trên K40 (ares) để đối chiếu metadata vùng nhớ TFT. UID 0, SELinux Enforcing. /proc/<pid>/maps đọc được và có 7.726 dòng ánh xạ, trong đó 6.207 có cờ đọc và 3.967 có cả đọc và ghi. Chỉ lưu số đếm. adb -d unroot đã đưa ADB về UID 2000.

## 2026-11-29 — Xem vùng ánh xạ theo process trên RAM Snapshot Lab

- Thêm tìm process, lọc quyền R/W/X, phân trang và xem chi tiết loại/kích thước vùng. API chỉ trả metadata của vùng. Dùng quyền ADB hiện tại trước, rồi tạm chuyển root với đúng thiết bị USB nếu cần. Backend trả ADB về quyền shell khi tự nâng quyền. Snapshot tổng hợp tiếp tục dùng backend pilot.
- Kiểm thử API trên K40: danh sách có 814 process. TFT trả 7.713 vùng, 6.213 vùng có cờ đọc và 3.973 vùng đọc/ghi. surfaceflinger và init lần lượt trả 1.471 và 1.590 vùng. Snapshot pilot đối chiếu 2/2 mẫu. ADB trở về UID 2000 và SELinux Enforcing. HTML/JS trả HTTP 200; không có phiên điều khiển trình duyệt cục bộ để bấm trực tiếp.

## 2026-11-29 — Snapshot ba vùng có quyền khác nhau trên K40

- Thêm mẫu C ARM64 tạo cùng lúc ba trang bằng mmap và đặt quyền bằng mprotect. Chọn write của chính tiến trình để đo số byte sao chép trên K40. Chạy qua ADB shell UID 2000. Build GCC cross trong WSL, lưu binary ngoài Git và tái dùng lưu trữ/lịch sử của Lab. Mỗi vùng có một fixture để đối chiếu từng byte.
- 21:19, chạy POST /api/runs với kind=permissions trên K40. Vùng rw- và r-- đọc đủ 4.096 byte mỗi vùng. Vùng --- đọc 0, thiếu 4.096 byte và trả EFAULT. Tổng 8.192/12.288 byte, 3/3 kết quả khớp dự kiến. SHA-256 K40 và laptop khớp. Pilot cũ vẫn xác minh 2/2 mẫu mã mẫu. Báo cáo ngoài Git: %LOCALAPPDATA%/tft-capture-evidence/ram-workbench/524b05af080641fa8d5ddbbfbc7fab85/report.json.
- So sánh root trên K40 theo yêu cầu, chạy cùng binary ARM64 và giữ PROT_NONE. Hai lượt POST /api/runs lần lượt dùng UID 2000 và UID 0. Cả hai đọc đủ 8.192 byte ở hai vùng đầu, vùng --- trả EFAULT và thiếu 4.096 byte. SHA-256 hai snapshot giống nhau. Bổ sung UID vào báo cáo, kết quả và lịch sử Lab. ADB đã về UID 2000, SELinux Enforcing. Báo cáo root: %LOCALAPPDATA%/tft-capture-evidence/ram-workbench/b983b2c53cd44429866dc2ecc32c92b3/report.json.

## 2026-11-29 — Mở cửa sổ điều khiển K40 từ Lab

- Nút kết nối gọi endpoint cùng nguồn và chuyển đúng thiết bị USB cho scrcpy. Dùng cấu hình đã thử trên K40 tháo màn. Mở cửa sổ SDL trên Windows và giữ tiến trình để các lần bấm sau dùng lại. Nhật ký nằm ngoài Git. Đã xác minh K40-Home có hình, yêu cầu lặp báo đã mở và yêu cầu thiếu Origin trả 403. [Hướng dẫn](../tools/mobile-capture/ram-workbench/README.md).

## 2026-11-29 — RAM Snapshot Lab V2

- Tái sử dụng nhánh codex/ram, worker tự cấp phát và ADB shell UID 2000. Chọn giữ kiểm kê procfs của fixture tách với điều kiện capture. Xem xét dùng reader của nhánh tham chiếu, sau đó chọn luồng tự chụp để giới hạn đúng vùng của tiến trình thử nghiệm. [Audit](RAM_SNAPSHOT_AUDIT.md).
- Dùng frame 1 KiB có offset, deadline monotonic và watchdog native. Worker nối tiếp trong phiên, giữ prefix hoàn chỉnh khi bị ngắt và ghi ZIP V2 sau kiểm tra hash. Reader V1 dùng offline. Kiểm thử Windows, WSL và Chromium được lưu trong [Audit](RAM_SNAPSHOT_AUDIT.md). K40 chưa hiện qua ADB khi chạy V2.

## 2026-11-30 — Kiểm thử K40 và so sánh archive V2

- Giữ một parser cho LF và CRLF sau khi ADB Windows trả CRLF trên K40. Kiểm thử fixture ở UID shell. 10/10 mẫu lặp đủ 8.192 byte, median 79,17 ms qua USB. [Báo cáo](RAM_SNAPSHOT_AUDIT.md).
- Ghép bộ đệm do fixture tự cấp phát theo vai trò thay vì địa chỉ tuyệt đối giữa các lần chạy. Đếm riêng byte chưa đối chiếu và các ánh xạ không thể ghép chắc chắn. [Mã diff](../tools/mobile-capture/ram-workbench/backend/owned_diff.py) và [bằng chứng kiểm thử](RAM_SNAPSHOT_AUDIT.md).

## 2026-11-30 — Tiến độ trực tiếp và phục hồi ADB

- Dùng transport ID ADB cho bộ chọn USB. Serial được dùng nội bộ để dọn đúng tệp tạm sau khi thiết bị kết nối lại. Tái sử dụng parser frame cho tiến độ và archive để chỉ đếm byte đã xác minh. Kiểm chứng trên K40 qua USB bằng một bản fixture riêng có nhịp chờ 180 ms mỗi frame. [Báo cáo kiểm thử](RAM_SNAPSHOT_AUDIT.md).

## 2026-11-30 — Điều khiển Android từ RAM Snapshot Lab

- Giữ scrcpy cho hình và cử chỉ. Dùng ADB với danh sách lệnh cố định cho các nút trong dashboard để người dùng có thể thao tác cả khi cửa sổ scrcpy chưa mở. API dùng kiểm tra Host và Origin hiện có, tìm thiết bị qua USB và gửi lệnh tới serial đã xác nhận. Nút điều khiển có thể dùng trong phiên snapshot. Phương án chỉ dùng phím tắt scrcpy đã được cân nhắc nhưng khó tìm hơn. [Mã điều khiển](../tools/mobile-capture/ram-workbench/backend/phone_window.py) · [Hướng dẫn](../tools/mobile-capture/ram-workbench/README.md).

## 2026-11-30 — Pilot telemetry RAM mobile trên Redmi K40 Gaming

- Dùng worktree riêng tách từ master rồi fast-forward tới 98614281 của codex/mobile-fixture-telemetry. Cách này giữ nguyên công việc chưa commit ở worktree chính. Đã cân nhắc tích hợp ngay vào nhánh đang mở.
- Dùng pipeline snapshot V2 và logcat hiện có của fixture ARM64, qua ADB shell UID 2000. Thêm số lần quan sát, số cặp và sai khác theo trường vào báo cáo replay, vì tổng số cặp có thể che khuất trường thiếu hoặc chưa hỗ trợ. Shop vẫn gắn unsupported.
- Chọn nhịp 500 ms cho lượt lặp 60 mẫu sau khi nhịp 250 ms có một lượt quá lịch. Kết quả lần lượt là 60/60 và 59/60. Sáu trường khớp ở mọi mẫu đã thu. Luồng giữ nhãn synthetic và cần bằng chứng trận được phép cùng nhãn độc lập để qua G1.
- [Báo cáo và hướng dẫn kiểm thử](../../tft-coach-mobile-ram/docs/handoffs/codex-mobile-ram-pilot.md) · [Mã replay](../../tft-coach-mobile-ram/tools/mobile-capture/ram-workbench/backend/owned_telemetry.py).

## 2026-11-30 — Import pmdump và ELF64 core vào RAM Snapshot Lab

- Phạm vi gồm import cục bộ, archive V2, Inspector, Hex và Diff. Chọn adapter riêng tạo archive V2 loại imported_memory, sau đó dùng chung API và giao diện phiên. Đã cân nhắc tích hợp binary upstream. pmdump giới hạn địa chỉ 32 bit và thiếu kiểm tra lỗi đọc từng trang. GitHub không phục vụ mã nguồn amdump ở thời điểm khảo sát.
- Ghi SHA-256 tệp nguồn và độ phủ theo các byte có trong tệp. Giữ phần thiếu như metadata. Diff ghép cùng định dạng trong cùng batch bằng địa chỉ và thuộc tính vùng. Chưa có danh tính tiến trình để ghép qua restart.
- Bằng chứng gồm 194 test Node, 47 test backend WSL và kiểm thử HTTP/Chromium headless. K40 ares đã xác nhận ABI arm64-v8a, shell UID 2000, SELinux Enforcing. Phần đọc live trên process debug cần mục tiêu được cấp quyền.
- [Báo cáo](../../tft-coach-mobile-ram/docs/handoffs/codex-ram-snapshot-import.md) · [Mã import](../../tft-coach-mobile-ram/tools/mobile-capture/ram-workbench/backend/import_snapshot.py).

## 2026-11-30 — Capture raw tiến trình ngoài qua quyền debug Android

- Chọn Android run-as theo allowlist của server và Linux process_vm_readv thay cho backend root/attach từ upstream. Dùng sandbox UID, package prefix và start ticks để khóa danh tính PID, sau đó giữ các kiểm tra truy cập của kernel. Đã cân nhắc LLDB và định dạng upstream. Hướng đã chọn chuyển byte thẳng vào pipeline V2 và có giới hạn từng lượt.
- Mỗi nhịp xử lý tối đa tám PID cùng package theo thứ tự yêu cầu. Lưu một archive mỗi PID và dùng chung Job Manager, deadline, cancel, USB transport, Inspector và Diff. Giới hạn 256 KiB payload mỗi PID để tránh kích thước snapshot vượt ngân sách phiên 64 MiB.
- Build AArch64 NDK thành công. WSL xác minh 262.144 byte từ process sleep thật và SHA-256 archive. 194 test Node và 50 test backend đạt. K40 chưa nghiệm thu vì app TFT trả package not debuggable và chưa có package debug đích khác được cấp quyền.
- [Mã native](../../tft-coach-mobile-ram/tools/mobile-capture/ram-workbench/backend/debug_reader.c) · [Kết quả và bước nghiệm thu](../../tft-coach-mobile-ram/docs/handoffs/codex-ram-debug-reader.md).

## 2026-11-30 — Quyền thực thi và lựa chọn reader trên RAM Snapshot Lab

- Thêm kiểm tra quyền theo thiết bị vào dashboard hiện có. Chọn tách UID ADB, bằng chứng root thực tế, UID run-as và khả năng đọc byte. Chỉ xác nhận root qua UID 0 đã quan sát. Tính năng Shell/Root hiện dùng để kiểm tra quyền. Đã cân nhắc lấy thuộc tính ro.debuggable làm tín hiệu root nhưng thuộc tính không xác nhận quyền đó.
- Tái sử dụng bộ chọn USB/package, scheduler và archive cho debug. Chỉ cho chọn PID theo package đã cấu hình và đã qua run-as. Kiểm danh tính và quyền đọc tiếp tục ở native worker. Chưa có tiến trình đích được cấp quyền để chạy benchmark root trên K40.
- Chromium xác minh phần hiển thị K40 ở UID 2000 và SELinux Enforcing. Phép kiểm thử giao diện giả lập xác minh payload hai PID continuous. 53 backend và 194 Node đạt.
- [Mã kiểm tra quyền](../../tft-coach-mobile-ram/tools/mobile-capture/ram-workbench/backend/reader_access.py) · [Bàn giao và kết quả](../../tft-coach-mobile-ram/docs/handoffs/codex-ram-debug-reader.md).

## 2026-11-30 — Audit độ mới HUD trên VOD Nifty file02

- Chọn phát lại các event OCR v2 của Nifty theo đúng đồng hồ media và báo riêng stale, withdrawn và absent. So cửa sổ 0, 1, 2 và 5 giây. Bảo toàn các trạng thái HUD hiện, một phần và bị che. Đã cân nhắc đưa các event lịch sử vào Observation V1, nhưng clip gốc chưa có bản cục bộ để xác minh. Giữ audit ở nguồn lịch sử và chưa đổi pipeline sử dụng giá trị.
- 1.449 event với ba bộ nhãn của một trận. Kết quả 5 giây khớp báo cáo gốc. 1 giây giảm lỗi timer cùng với giảm độ phủ vài trường kinh tế. Chưa chọn ngưỡng dùng chung. 2 test audit đạt.
- [Mã audit](../../tft-coach-hud-audit/scripts/hud-campaign/audit_collector_freshness.py) · [Bằng chứng và kết quả](../../tft-coach-hud-audit/docs/handoffs/codex-hud-freshness-audit.md).

## 2026-11-30 — Timeline kinh tế offline từ Observation V1

- Chọn reducer một trận và một trục thời gian, ghép nhiều stream chỉ khi bên gọi xác nhận cùng đồng hồ match đã căn chỉnh. Mỗi trường giữ provenance, tự hết hạn theo maxAgeMs do người chạy chọn và trả conflict khi nguồn đang còn hạn bất đồng. Đã cân nhắc chuyển thẳng sang hot path của engine, nhưng archive hiện chưa đủ trường. Tái dùng cổng readiness V1 trong replay.
- Đối chiếu offline trên 23 log Set 18 ghim ở 1b4c4689. 174.492 observation cho 190.339 snapshot, 0 snapshot sẵn sàng replay kinh tế. SHA-256 khớp ở hai lượt của mẫu file02, 202 Node test đạt. Cửa sổ 250 ms chỉ dùng cho đợt kiểm tra này.
- [Triển khai](../../tft-coach-hud-audit/src/ingest/observationTimeline.js) · [Cách chạy và bằng chứng](../../tft-coach-hud-audit/docs/handoffs/codex-observation-timeline.md).

## 2026-11-30 — Căn chỉnh archive HUD và sự kiện thưa Nifty

- Chọn schema tft.observation.delta.v1 cho sự kiện cập nhật thưa, dùng chung validation giá trị/nguồn. Đã cân nhắc chuyển tất cả sự kiện thành snapshot V1 có trường unknown, nhưng cách đó làm mất nghĩa omission. Audit cũ vẫn kiểm snapshot V1, timeline đọc được cả hai schema theo stream.
- Chốt ghép thử file02 vì hai sổ nguồn ghi cùng VOD và cùng đoạn 3.180–5.350 giây. Ghim SHA-256 manifest và log. Giữ patch null, bảo toàn provenance và không dùng nhãn độc lập làm đầu vào. Đây là căn chỉnh theo sổ nguồn, chưa đo lệch giữa khung hình.
- 7.629 khung và 260 event được hỗ trợ. Ở 250 ms, vàng heldout2 phát 26/38, đúng 24/26. Ở 1.000 ms có 14 snapshot báo mâu thuẫn vàng trên toàn timeline. 204 test Node đạt. Cổng replay vẫn đóng vì thiếu HP/patch.
- [Adapter](../../tft-coach-hud-audit/src/ingest/alignedHudArchive.js) · [Sổ nguồn và báo cáo kiểm thử](../../tft-coach-hud-audit/docs/handoffs/codex-archived-hud-alignment.md).

## 2026-11-30 — Đưa HP chú thích có định danh vào timeline file01

- Chọn chú thích file01 và hàng thanh máu đã định danh để phát HP theo đúng mốc. Chỉ phát observed khi số HP và hàng đã định danh cùng ghi một giá trị. Ước tính, xung đột và thiếu giữ trạng thái riêng; không nạp nhãn heldout file02 vào producer.
- Mở rộng adapter căn chỉnh hiện có để nhận collector v1 và một nguồn HP có hash riêng. Đã cân nhắc sao chép HP theo cả vòng, nhưng không có chứng cứ để gia hạn. Giữ patch null vì sổ nguồn ghi 18.6 nhưng chưa xác minh media.
- Trong 60 mốc có 42 HP observed, 7 estimated, 11 unknown. Ở ngưỡng thử 250 ms, 56 snapshot có HP và vàng, 2 có thêm stage, 0 qua cổng replay. 205 Node test đạt.
- [Mã adapter](../../tft-coach-hud-audit/src/ingest/alignedHudArchive.js) · [Nguồn và báo cáo](../../tft-coach-hud-audit/docs/handoffs/codex-archived-hp-telemetry.md).

## 2026-11-30 — Kiểm catalog shop trước khi dùng cho replay

- Chọn một phép audit opt-in trong replay HUD. Ghim SHA-256 catalog OCR và roster CDragon, kiểm cùng set, ID, tên và bậc từ ba nguồn. Giữ giá từ log tách khỏi bậc và ghi thẻ đặc biệt riêng. Đã cân nhắc điền cost từ catalog nhưng chưa có bằng chứng ghép build với từng trận.
- Trong 23 log có 380.821 ô tướng khớp candidate, 2.163 ô có giá khác bậc và 31.787 khung có đủ năm ô ứng viên. Không thay Observation V1 hoặc trạng thái abstain. 206 test Node đạt.
- [Mã audit](../../tft-coach-hud-audit/src/ingest/hudShopKnowledge.js) · [Cách chạy và kết quả](../../tft-coach-hud-audit/docs/handoffs/codex-hud-shop-knowledge.md).

## 2026-11-30 — Cổng replay Decision Engine theo patch và bằng chứng

- Chọn CLI đánh giá offline riêng, tái dùng validator Observation V1, engine và lời giải thích hiện có. Điều kiện gồm nguồn quan sát còn hạn, pha planning, shop đủ trường, hồ sơ cùng set/patch và context đúng timestamp. Đã cân nhắc dùng replay legacy điền mặc định hoặc đánh giá riêng chuyển động vàng; hai cách không kiểm được dữ liệu đủ cho mọi ứng viên của engine.
- Knowledge có tham chiếu và trạng thái verified/synthetic/candidate, chỉ hồ sơ hợp lệ đúng scope mới được dùng. Context bổ sung board, bench, free rolls, mục tiêu và dữ liệu pool theo ô, gắn hash input và evidence ID. Accuracy để null khi chưa có nhãn độc lập.
- Hai timeline archival cho 19.348 lần abstain và 0 lần gọi engine. Test synthetic có giá 0 xác nhận đường engine. [Mã gating](../../tft-coach-hud-audit/src/ingest/offlineDecisionReplay.js) · [Hướng dẫn và bằng chứng](../../tft-coach-hud-audit/docs/handoffs/codex-offline-decision-evidence.md).

## 2026-11-30 — Adapter bằng chứng hậu trận Riot TFT

- Chọn nguồn TFT Match History và một đường CLI chạy offline trên JSON đã xuất hoặc tải một match theo yêu cầu. Raw giữ ngoài Git, bản tóm tắt dùng alias, trường allowlist và SHA-256; loại Riot ID, PUUID và match ID gốc. Đã cân nhắc ghép trực tiếp kết quả cuối vào Observation V1, nhưng gold/level hậu trận có nghĩa khác dữ liệu trong round.
- Giữ build client và patch riêng. Placeholder để unknown và patch để null cho đến khi có bằng chứng ghép build với patch. Không dùng metadata hậu trận để điền field timeline.
- 212 Node test đạt, CLI normalize được kiểm bằng payload synthetic. Fetch chưa được thử với credential thực và chưa có export thật đã cấp quyền.
- [Adapter](../../tft-coach-hud-audit/src/ingest/riotPostmatch.js) · [Hợp đồng và cách chạy](../../tft-coach-hud-audit/docs/handoffs/codex-riot-postmatch-evidence.md).

## 2026-12-01 — Chạy cục bộ VOD Chat Worker

- Chọn worktree `tft-coach-vod` đang sạch để checkout nhánh `codex/vod-chat-worker` ở `3f23ade2`. Đã cân nhắc chuyển nhánh trong thư mục chính, nhưng thư mục đó đang có thay đổi RAM chưa commit. Cài dependency vào virtualenv riêng trong `.cache/chat-worker-venv` và chạy bước login bằng profile Chrome mặc định của worker.
- Xác minh CLI và cửa sổ Chrome đã mở ChatGPT. Chạy thử bộ test VOD Factory trên Windows, 3 đạt và 1 lỗi SHA-256 ở `test_reclaim_and_atomic_submission`. Cần đăng nhập và cung cấp clip trước khi chạy job VOD.
- [Hướng dẫn Chat Worker](../../tft-coach-vod/vod-factory/tools/chat-worker/README.md) · [Bộ test VOD Factory](../../tft-coach-vod/vod-factory/tests/test_factory.py).
