# RAM Snapshot Lab — trạng thái nghiệm thu

Cập nhật 2026-11-30 trên nhánh `codex/lab-lldb-session`, từ base `970837ea92e49bc1b4a06af77227fe8bf8e3abee`. Source nghiệm thu `4fa298ce8dacdae5c8d43536da68a79746756fb2`. Lab chạy trên Windows, build và chạy regression native trên WSL Ubuntu 24.04. Thiết bị nghiệm thu là Redmi K40 Gaming (`ares`), Android API 34, ARM64, ADB shell UID 2000 và SELinux Enforcing.

## Trạng thái

| ID | Trạng thái | Evidence hoặc tiêu chí chưa đạt |
|---|---|---|
| R01 — Ngữ cảnh shell, debug, root | DEVICE_VERIFIED | K40 Lineage userdebug. ADB UID 2000 (`u:r:shell:s0`) chuyển sang UID/GID 0 (`u:r:su:s0`) qua `adb root` với xác nhận của người vận hành. SELinux Enforcing. Lệnh `su` không khả dụng. Đã trả ADB về UID 2000. |
| R02 — Root child reader trên K40 | DEVICE_VERIFIED | ARM64 single, nhiều child và continuous chạy qua dashboard. Đối chiếu đủ 36.864 B, kiểm Archive V2, Hex và Diff. Kiểm thêm timeout, short read, child thoát và phục hồi sau reset USB ADB. |
| R03 — Root reader ứng dụng tổng quát | IMPLEMENTED | Root App Reader đã đọc byte trực tiếp trên K40 qua ADB root. Gate hai ứng dụng độc lập vẫn mở. Xem [R03](#root-app-reader-r03). |
| D01 — Debug reader | DEVICE_VERIFIED | APK debug của Lab có hai tiến trình thật. Single, continuous, partial do giới hạn byte, timeout, process restart và reset transport USB chạy trên K40. Snapshot và byte đối chiếu bên dưới. Trường hợp kernel tái dùng đúng số PID được kiểm qua start ticks ở regression. Chưa tái tạo cùng số PID trên K40. |
| D02 — Ngân sách capture debug đến 4 MiB | DEVICE_VERIFIED | Hai PID trên K40, 6/6 snapshot nhận đủ ngân sách, có dữ liệu mẫu so sánh trực tiếp và kiểm Archive V2, Hex, Diff. Đã kiểm timeout và phục hồi sau reset transport. |
| L01 — LLDB offline | TESTED | LLDB 18.1.3 thật đọc ARM64, architecture và UUID đối chiếu GNU Build ID. |
| L02 — LLDB live evidence | DEVICE_VERIFIED | LLDB 18.1.3 trên WSL và NDK lldb-server 18.0.4 trên K40. Phiên PID 14612 xuất stop ID 1, 32 thread, 4 module và symbol frame đầu. Đối chiếu console LLDB rồi detach. Chromium mở được JSON. |
| L03 — Detach từ console Lab | DEVICE_VERIFIED | PID 15586, 29 thread, 4 module. `lab-detach-live` kiểm PID/session/stop ID, detach thành công, app vẫn chạy và ADB forward đã được dọn. |
| L04 — Điều phối debugger từ dashboard | DEVICE_VERIFIED | Hai phiên đồng thời trên K40. Đã kiểm attach/detach riêng từng PID, timeout, giữ evidence sau reset USB và attach mới trên transport mới. Chi tiết ở [nghiệm thu L04](#lldb-dashboard-l04). |
| P01 — Perfetto profile | DEVICE_VERIFIED | Perfetto Android v42.0, Trace Processor v59.1. Hai PID/UPID, counter RSS và swap, biểu đồ và tải report đã chạy qua Chromium. |
| P02 — Perfetto cancellation và cleanup | DEVICE_VERIFIED | Xác minh phiên có tên biến mất khỏi `perfetto --query` khi hủy, sau host crash và khi cắm lại sau 79,67 giây rời cáp. Profile đã công bố giữ nguyên SHA-256. |
| E01 — ELF/DWARF | TESTED | pyelftools 0.33 trên Windows/WSL. Đối chiếu ARM64 với readelf và addr2line, kiểm file stripped, core thật và ELF bị cắt ngắn. Symbolization có giới hạn quét và chỉ dùng debug info nhúng. |
| B01 — CMake NDK | DEVICE_VERIFIED | Cả ba executable ELF64 AArch64 PIE, API 24, đã chạy trên K40. SHA-256 của root child v2 được đối chiếu giữa host và K40. |
| Q01 — Regression | DEVICE_VERIFIED | Windows Python 94 đạt, 3 skip dành cho native Linux. WSL Python 97/97 gồm native fixture. Node 194/194, validator LLDB 9/9. Chromium E2E trên K40 chạy Debug Reader, Perfetto, LLDB và mở báo cáo ELF. |

`DEVICE_VERIFIED` xác nhận các phép thử nêu trong hàng. Các tiêu chí còn mở nằm cạnh hạng mục tương ứng.

## Benchmark USB

### Native Debug Reader

- APK thử nghiệm `org.ramlab.acceptance` có hai tiến trình, mỗi tiến trình tạo một mapping 128 KiB với byte tại offset `i` bằng `(31 × i + PID) mod 256`. Reader thu byte thật từ app bằng `process_vm_readv`. Đối chiếu payload vùng `[anon:ramlab-acceptance]` sau khi mở ZIP V2 và kiểm SHA-256 từng archive qua Inspector.
- Single session `2faf44e8cc7a439ba3863b970fe47a99` nhận 262.144 byte. Continuous session `38622841dfb7495588a9536ee346cabb` chạy 10 nhịp trong 20 giây với hai PID và tổng 20 snapshot.
- 2.473–2.481 mapping/PID/snapshot, 5.242.880 byte thực nhận, trong đó 2.621.440 byte khớp mẫu độc lập. Coverage theo mapping có cờ đọc là 0,01683–0,01685%. 20/20 snapshot qua kiểm mẫu và SHA-256, 0/20 snapshot có độ phủ toàn phạm vi vì giới hạn 256 KiB/PID. Mất nhịp 0/10.
- p50/p95/p99 là 190,5/302,9/326,3 ms tính theo thời lượng một capture do backend báo cáo, trước ghi ZIP. Throughput trong thời gian đọc khoảng 1,25 MB/s, tính cả thời gian giữa các nhịp khoảng 262 kB/s. Archive tổng 33.759.044 byte (chưa gồm manifest phiên).
- Đo riêng trên Windows bằng psutil, backend idle 0% một lõi và đỉnh RSS 29.810.688 B trong 4 giây. Lượt capture hai PID chu kỳ 1 giây dùng trung bình 7,32% một lõi và đỉnh RSS 35.217.408 B trong 10 giây. Các số này tính cho Python server, gồm API và ghi archive.
- Trên K40, đo helper bằng `run-as <package> /system/bin/time -v <helper> --capture …` qua 10 lượt với hai PID. Mỗi lượt nhận 262.144 B và qua đối chiếu mẫu. CPU user+system 50,6–67,8 ms/lượt (median 57,4 ms), max RSS 3.724–3.928 KiB. Số này đo tiến trình helper, file `native-resource-benchmark.json` giữ kết quả từng lượt.
- Timeout 10 ms trả 0 B và `timeout` (`e51d00f39d6e43b58da134c531596c0e`). Phiên kế tiếp nhận 262.144 B. Sau restart tiến trình thử nghiệm, snapshot cũ còn truy cập được, PID cũ trả `process_changed`, PID mới chụp được 262.144 B.
- `adb usb` trong lúc chụp đổi transport 9 → 10. Job `d1081b269c384c0c9c864fa9f9d66549` trả `PARTIAL/transport_lost`, giữ hai snapshot 524.288 B. Job trên transport mới nhận lại 262.144 B. Phép thử dùng reset ADB USB được phần mềm khởi tạo.

### Perfetto

- Job `c2e479c754644578b94e919289d26c83` thu 42 mẫu từ hai UPID trong 10 giây với chu kỳ yêu cầu 500 ms. Trace 146.058 B, mất 11.000 ms để thu và 632 ms xử lý trên host. SHA-256 nguồn `0ea742cfd0635fa294f7f7dccd121f1af65a882ed8f45180a4c7b005be93b289`. Bảng `stats` có counter buffer loss, tổng số counter loss/error khác 0 là 0. Các số liệu lấy từ timestamp nano giây và counter byte của `linux.memory.process`.
- Job `faf67258e3f94c16a1239eb8312f058b` có 17 mẫu/UPID. Chu kỳ p50/p95/p99 là 499,94/500,75/500,95 ms, RSS tối đa 189.902.848 và 189.796.352 B, swap 0 B. Trong cửa sổ thu 8 giây, Python host dùng 1,17% một lõi và đỉnh RSS 24.297.472 B. Toybox `top` lấy mẫu `traced` và `traced_probes`: 0–4% CPU khi đang profile, RSS lần lượt 5,2–5,4 MiB và 5,3 MiB. JSON 4.473 B. Số đo CPU/RSS này chỉ gồm các tiến trình được lấy mẫu.
- Job hủy `c8c5db920beb43c191452724170c85b6` không có báo cáo hoặc thư mục staging sau khi kết thúc. Deadline trên điện thoại vẫn áp dụng.
- Chromium 156.0.8078.4 đã chạy chọn thiết bị, package và PID, single, continuous, Hex Viewer, Diff, xem timeline theo UPID, tải profile, cancel và mở LLDB JSON.

### Native build và ELF

Bản build thử nghiệm dùng NDK r27d (`27.3.13750724`), Clang 18.0.4, CMake 3.28.3/Ninja, `arm64-v8a`, `android-24`, `RelWithDebInfo` và `TFT_OWNED_TELEMETRY=ON`.

| Binary | SHA-256 |
|---|---|
| `debug-reader-arm64` | `66d0fec9f383cc2e1c20c51cef9ebc571200e852d4d231b237fdb21e442194fe` |
| `permission-probe-arm64` | `7fa8a8981da3c6491ccf7dd382d8bb642354335924d09e854d235de2633a56d3` |
| `root-child-probe-arm64` | `0451f6792c0cb9f29c8a188ea36b6f77f5fae3dcccc911d46b6cd4bdd65fabe9` |

GNU Build ID của debug reader `50ed9fd2eb6be7bf324bf95643d079f64cd52dc2` trùng readelf và UUID của LLDB. `--address 0x1020` trả `main+0x0 · debug_reader.c:156`, khớp addr2line. File `app_process64` từ K40 được nhận dạng ARM64 stripped. Core ELF64 sinh từ tiến trình `/bin/true` do GDB khởi chạy được nhận dạng `ET_CORE`. Header ELF dài 6 byte bị từ chối.

## Chạy lại và mở evidence

- [README Lab](../tools/mobile-capture/ram-workbench/README.md) chứa lệnh CMake, yêu cầu APK debug, tool versions và lệnh regression.
- Evidence cục bộ trên máy nghiệm thu nằm dưới `%LOCALAPPDATA%/RAMLabTools`. Snapshot/manifest nằm trong `evidence-final/v2/<session>`. Báo cáo LLDB, ELF và nhật ký benchmark Chromium nằm cùng thư mục công cụ. Binary, APK, snapshot và trace thô lưu ngoài Git.
- Bàn giao nền: [Debug Reader](handoffs/codex-ram-debug-reader.md), [Root child](handoffs/codex-root-child-acceptance.md), [Perfetto và ELF](handoffs/codex-lab-perfetto-elf.md), [LLDB](handoffs/codex-lab-lldb-session.md).

## LLDB dashboard L04

Nghiệm thu 2026-11-30 trên source `2410f1eab835e853926a0f80bbf87a4a1025fc8b`. Redmi K40 Gaming, Android API 34, ADB shell UID 2000, SELinux Enforcing. Host Windows dùng LLDB và lldb-server NDK r27d 18.0.4. SHA-256 helper đóng gói là `ff96d83baa872b2226bb1f4f38cd38aa2622416722fb76543cc536edfeea3018`. APK `org.ramlab.acceptance` do Lab build, `run-as` UID 10200. Chromium 156.0.8078.4.

### Attach, detach và quyền

- Hai attach đồng thời cho PID 16833 và 16896. Phiên `83b783d981f84fbd8155b918a4ae65af` xuất 31 thread, 3 module và 31 symbol frame đầu. Phiên `136ab7478b0a491a962ba71e16bc7aa4` xuất 30 thread, 3 module và 30 symbol. Chromium mở JSON trong Inspector và tải được `stop-1.json`.
- Detach PID 16833 trả `DETACHED` trong khi PID 16896 vẫn có tracer. PID 16833 giữ nguyên danh tính và trở lại `TracerPid: 0`.
- API trả 400 khi thiếu xác nhận hoặc package nằm ngoài allowlist, 409 khi trùng phiên cùng PID. PID 1 dưới package đã cấp quyền bị từ chối lúc kiểm danh tính, trước khi mở forward hoặc chạy lldb-server.

### Timeout

- Phiên `ec9b810938d4444786de52bae574ad2c` hết hạn attach 1,5 giây trong giai đoạn `ATTACHING`. Kết quả `TIMED_OUT/attach_timeout`, không có report, helper và forward đã dọn. PID 16833 trở lại `TracerPid: 0`.
- PID 16896 đã attach với hạn giữ 12 giây rồi kết thúc `TIMED_OUT/session_timeout`. Stop report vẫn tải được và tracer trở về 0.

### Mất USB và kết nối lại

- Reset transport qua `adb -t 10 usb` trong khi hai phiên đang dừng. Phiên `ba845c92ec26452e97a2aa74e8fbbb18` và `095c6b722b37465688bd6313da6b5820` đều trả `DISCONNECTED/transport_lost`. Cả hai báo cáo stop vẫn đọc được. Sau reset, cả hai app giữ PID và `TracerPid: 0`.
- Chromium quét lại USB, chọn transport 11, xác nhận và mở phiên `17901d8526c248c8a1bc43ffb006ba3c`; attach và detach thành công. Phép thử dùng reset ADB USB được phần mềm khởi tạo. Hành vi khi rút cáp lâu hơn deadline chưa được đo trực tiếp.

### Cleanup và regression

- Sau các phiên, `adb forward --list` không còn rule Lab, danh sách tiến trình trên K40 không còn lldb-server, Windows không còn worker `lab-managed-session` và evidence không còn thư mục staging `.lldb-*`. Lab yêu cầu detach trước. Nếu worker không phản hồi, chỉ kết thúc helper đã kiểm executable, dòng lệnh, PID đích và nonce riêng của phiên trong sandbox. Watchdog có giới hạn cưỡng bức nếu USB tiếp tục mất.
- Windows Python 91 đạt, 3 skip native. WSL Python 94/94 gồm native fixture. Node 194/194 và validator LLDB 9/9. Chromium E2E có thiết bị thật.
- Evidence cục bộ lưu ở `%LOCALAPPDATA%/RAMLabTools/evidence-l04-release/v2/lldb`. Log `%LOCALAPPDATA%/RAMLabTools/l04-browser.log` có SHA-256 `2927ccf1105c0a006ab3e20d9af221d4dceea3ad40a6e917a1bdfc9eb7eedba9`. Ảnh hai phiên đồng thời là `l04-concurrent.png`.

## Nghiệm thu bổ sung R01–R03, D02 và P02

Nghiệm thu 2026-11-30 trên source `1d482cb4e51c24394462b32258c81de6028fb5dd`, base `4e22a063dac19318ee5a5af480d8c1b532eb1692`. Dùng Redmi K40 Gaming ARM64 API 34, Windows, WSL Ubuntu 24.04, NDK r27d, Chromium 156.0.8078.4, Perfetto Android 42.0 và Trace Processor 59.1.

### Quyền root trên K40

- K40 chạy Lineage `userdebug`, API 34, ARM64. Ban đầu `id -u` trả 2000, `id -Z` trả `u:r:shell:s0` và ROM không có lệnh `su` khả dụng. Sau khi người vận hành đồng ý, `adb root` khởi động lại adbd trên transport 16. Kết quả là UID/GID 0, `u:r:su:s0`, `service.adb.root=1` và SELinux Enforcing. Khi nghiệm thu xong, Lab dọn hai binary thử, xóa thư mục thử do lần chạy tạo và dùng `adb unroot`. Kiểm tra lại được UID 2000, `u:r:shell:s0`, SELinux Enforcing.
- UID 0 xác nhận danh tính thực thi. Quyền đọc chéo tiến trình phải được kiểm theo tiến trình và policy hiện hành. `process_vm_readv` chịu kiểm tra quyền truy cập kiểu ptrace của kernel. [Linux process_vm_readv](https://man7.org/linux/man-pages/man2/process_vm_readv.2.html)

### R02 trên K40

- NDK r27d, Clang 18.0.4, ARM64 API 24. Helper `root-child-probe-v2`, Build ID `152488d088341c3f72b793a8e082f64fc568976a`, SHA-256 `fd6e87c8f848d7461c08a262b82ceee048f0ea7af6376a1c46fc1518e08bec07`. Xác minh SHA-256 trùng host và thiết bị, owner root:root, quyền 0700 và SELinux label `u:object_r:system_data_file:s0`. Capture ghi phương thức ADB, UID 0 và context `u:r:su:s0`.
- Chromium 156.0.8078.4 chạy single một child `cd16cc40c21f4bb48a244a7a803ba816` (4.096 B), single hai child `8be608a0861747ea9fccf5ca13545b6b` (8.192 B) và ba nhịp continuous hai child `707111e442e4428e90c0630523a02ce9` (24.576 B). Đối chiếu 9/9 archive và từng byte theo `(17 × (child_index + 1) + sequence) mod 256`. Hex hiển thị mẫu 0x12, Diff cùng child so sánh 4.096 B, cả 4.096 B thay đổi.
- Tổng cộng 5 PID, 9 lượt đọc mapping, mỗi lần một buffer đăng ký. Độ phủ byte và mapping trong phạm vi đăng ký 100%, độ phủ toàn tiến trình chưa đo. Yêu cầu/nhận 36.864/36.864 B, 9 thành công, 0 lỗi ở nhóm đo và 0/3 nhịp continuous bỏ lỡ. Throughput payload 0,227 MB/s, latency p50/p95/p99 lần lượt 14,389/31,472/36,283 ms (9 lượt, trước khi ghi ZIP), tổng 73.927 B archive. Chưa đo CPU/RAM riêng cho đường R02.
- Dừng một child do helper tạo để buộc hết thời hạn chờ ACK. Trả `timeout`, 0 B sau 1,007 giây. Ca child thoát trả `process_changed`, 0 B. Ở cả hai ca, PID child thoát nằm ở trạng thái zombie suốt phiên nên kernel giữ số PID, yêu cầu tiếp theo vẫn trả `process_changed`, child còn lại đọc đúng 4.096 B và cả hai được dọn khi đóng phiên. Không cưỡng bức tái cấp cùng số PID.
- Bản ARM64 chỉ dành cho fault test chia remote iovec thành 2.048 B trong buffer hợp lệ rồi tới một địa chỉ chưa map. Kernel trả đúng 2.048 B qua `process_vm_readv`. Adapter ghi `partial_read`, khớp toàn bộ phần đã nhận và giữ cờ xác minh đầy đủ ở false. SHA-256 bản fault test `456e20de2a5822788f3d9637e8a2c48b1d2d9c4da064d102493212b69e788985`.
- Reset USB bằng `adb usb` giữa phiên `c0eac8d9d0354645a8b26787d83461e0`. Transport 17 → 18 và job kết thúc `PARTIAL/transport_lost`. Hai archive đã công bố giữ SHA-256, không còn helper hoặc ADB forward. Phiên mới `b6fc427fa3204939a37b4fa25b7d88fa` đọc 8.192 B. Thời gian reset và kiểm tra chụp lại 3,22 giây. Ca R02 này dùng reset kết nối ADB. Ca rút cáp vật lý ở mục Perfetto bên dưới.
- Evidence ở `%LOCALAPPDATA%/RAMLabTools` gồm `r02-browser.log`, `r02-benchmark.json`, `r02-native-cases.log`, `r02-usb-retry.log` và `evidence-root-r02/v2/<session>`.
- Regression qua WSL 97/97, Windows 94 đạt và 3 skip native, Node 194/194, LLDB validator 9/9 và native process-exit trên WSL. Chromium trên K40 kiểm lại Debug Reader, Perfetto capture và cancel, LLDB attach/detach và ELF Inspector trong `r02-full-browser.log`. Kiểm tra cuối thấy bảng Perfetto trống và không có helper hoặc ADB forward của Lab.

### R03 và backend debug theo quyền package

- Giữ bộ chọn Device/Package/PID và job chung. Debug Reader yêu cầu package có trong cấu hình, xác minh `run-as` và SHA-256 helper, kiểm UID, tên tiến trình và start ticks trước khi trả byte. Android Studio/LLDB là đường debug chính thức có thể dùng cho app hỗ trợ native debugging. Quyền `profileable` chỉ áp dụng cho hoạt động profiling theo nền tảng. [Android Native Debugging](https://developer.android.com/studio/debug) · [Android Profiling](https://developer.android.com/studio/profile)
- K40 ở ADB UID 2000, thử hai APK debug do người vận hành kiểm soát gồm `org.ramlab.acceptance` (UID 10200, PID 21094/21197) và `org.ramlab.acceptance.second` (UID 10199, PID 22459/22602). Qua Job Manager, mỗi app chạy single một PID và hai nhịp với hai PID. Báo cáo `r03-debug-apps.log`, archive tại `evidence-root-r03/v2/<session>`. 10 snapshot xác minh SHA-256, nhận 41.943.040 B và đối chiếu độc lập 31.457.280 B vùng mẫu. Gửi PID thuộc app thứ hai qua package thứ nhất bị từ chối `FAILED/target_unverified` với 0 B (job `e414e60a31254d8e8010462ecea361c9`, `r03-cross-package.json`). Đã gỡ APK thứ hai sau lượt kiểm.
- R03 giữ `BLOCKED`. Hiện chưa có quyền đọc raw theo đích cho backend root ngoài tiến trình do Lab tạo. Để tiếp tục, cần cơ chế cấp quyền có thể kiểm tra ở từng tiến trình ngoài Lab, rồi xác minh byte trực tiếp và kiểm single, nhiều PID, continuous, từ chối sai danh tính và phục hồi lỗi qua backend đó trên các app do người vận hành kiểm soát. Evidence từ debug, fixture, profile hoặc import giữ theo phạm vi nguồn tương ứng.

### Ngân sách Debug Reader

- App debug `org.ramlab.acceptance` PID 21094 và 21197, mỗi tiến trình tạo 3 MiB tại mapping `[anon:ramlab-acceptance]`. Đối chiếu từng byte với `(31 × i + PID) mod 256` từ fixture độc lập với reader. Single mặc định `7f9cfd9fb2094edea31eeae552619599` nhận 262.144 B.
- Phiên `ff0437d4b1844dd89de69c31a1703457` chạy 3 nhịp/24 giây với hai PID. Cả 6/6 snapshot nhận đủ ngân sách 4 MiB, qua SHA-256 và đối chiếu tổng 18.874.368 B trên 25.165.824 B đã nhận. Trạng thái gồm 6 partial do ngân sách, 0 full, 0 timeout, 0 failure và 0/3 nhịp bỏ qua. Chromium kiểm thêm Hex ở vùng mẫu và Diff cùng PID.
- Mỗi PID/snapshot kiểm kê 2.477–2.499 mapping, 2.185–2.192 vùng có cờ đọc, 1 vùng đọc trọn và 1 vùng đọc một phần. Phạm vi vùng có cờ đọc là 1.559.773.184–1.561.931.776 B. Độ phủ byte 0,2685–0,2689% và độ phủ mapping đọc trọn 0,0456–0,0458%. Cờ đọc mô tả mapping và có thể rộng hơn quyền đọc chéo tiến trình thực tế.
- Throughput trong thời gian capture khoảng 7,11 MB/s. Latency p50/p95/p99 là 571,6/763,1/789,8 ms trên 6 mẫu, trước khi ghi ZIP. Archive tổng 33.750.937 B. Sáu lượt đo riêng bằng Android `time -v` cho CPU user+system 133,1–277,5 ms/lượt và max RSS 3.700–3.808 KiB.
- Timeout 10 ms ở phiên `19af89f94928470fbdbb0e73abe05524` trả 0 B. Reset ADB giữa phiên `fd7b0d13d4e645a0a210bcaa332b5962` đổi transport 14 → 15. Job trả `PARTIAL/transport_lost` và giữ archive 4 MiB đã xác minh SHA-256. Phiên `5556bd4f7c63445fb0ca4588d1a2d862` chụp lại đủ 4 MiB.

### Perfetto cancellation, host crash và rút cáp

- Phiên `0bbffca872784c6ab0fc211f3740bc6f` hoàn thành 20 mẫu/2 UPID, timeline Chromium đọc được và `remote_state: absent`. Phiên `2bc53135880044c5b56c8055040a0e1f` được quan sát đang hoạt động trước khi hủy, sau đó trả `CANCELLED/cancelled_remote_stopped` và biến mất khỏi bảng session. Lab đã dọn staging cục bộ.
- Tắt cưỡng bức Python backend trong khi `a43a6206f4ae4c789d3da36aa7df1edd` đang trace. Query thấy phiên remote biến mất sau 17,954 giây. Kiểm ngưỡng dọn staging bằng cách đặt mtime artifact crash lùi 310 giây rồi khởi động lại Lab. Staging được dọn, profile trước crash giữ nguyên SHA-256 và phiên mới chạy thành công.
- Rút cáp khi `4b6968b87c30452cba2b5fa3b8b77d5a` đang trace. Cả ADB và Windows USB đều thấy thiết bị rời kết nối. Thời gian offline 79,67 giây. Job trả `FAILED/transport_lost` và công bố remote chưa xác minh khi máy vắng. Khi cắm lại, transport đổi 13 → 14, truy vấn trực tiếp xác nhận phiên cũ đã biến mất. Staging đã dọn, SHA-256 profile trước đó giữ nguyên và phiên `e5008d1f3afd4cb2b045f302d8f86adc` thành công.

### Native build, regression và evidence

- CMake NDK r27d ARM64, API 24. SHA-256 Debug Reader v2 `397b6be16a71a1f943e5fef77b3a81f99f372a244f0e25ec0815b0730aff32bb`, root helper `cd26b9f806b4e463c8fbfae6e444582a6bd8305a06ae68587b6fa149cbcc9706`, permission probe `7fa8a8981da3c6491ccf7dd382d8bb642354335924d09e854d235de2633a56d3`.
- Windows Python 94 đạt và 3 skip native, WSL Python 97/97, Node 194/194, LLDB validator 9/9. Chromium on-device kiểm cả attach/detach LLDB và mở ELF JSON. pyelftools và readelf cùng trả Build ID `a280bdbc1b26836afba2fe59406ff87e0443bc95` cho reader v2. Kiểm tra cuối thấy bảng Perfetto trống, không còn helper reader/debugger và không còn ADB forward của Lab.
- Evidence và script ở `%LOCALAPPDATA%/RAMLabTools`. Mở `evidence-gates/v2/<session>`, `gates-browser.log`, `native-gates-benchmark.json`, `gates-debug-recovery.log`, `gates-usb-physical.json` và `gates-host-crash.log`. Crash test dùng `evidence-gates-crash/v2`.

## Nghiệm thu cuối

Chạy trên Redmi K40 Gaming và Windows từ base `f457446b4ff717cd79fe228694b3205ce5726c8a`. Evidence thử nghiệm mới lưu dưới `%LOCALAPPDATA%/RAMLabTools/evidence-final-acceptance/v2`; log nằm cùng thư mục công cụ.

| Gate | Trạng thái | Bằng chứng hoặc điều kiện còn thiếu |
|---|---|---|
| P0 · R03 | IMPLEMENTED | Native reader ARM64, APK ghim SHA-256, probe đọc kernel và tích hợp dashboard đã chạy. Thiếu evidence từ hai app độc lập. |
| P1 · Độ phủ và storage | DEVICE_VERIFIED | Chạy 4 MiB/PID tới giới hạn 64 MiB trên K40, giữ archive và đo counters trên đích. Kiểm thêm dữ liệu thiếu, hạn archive và SHA-256 trong regression. |
| P2 · Benchmark Root Child | DEVICE_VERIFIED | Chạy 54 giây với bốn tiến trình. Đo CPU, RSS, tốc độ đọc, latency, bytes, tỷ lệ thành công và nhịp bỏ lỡ. Thiếu benchmark R03 cho tới khi R03 có backend được cấp quyền. |
| P3 · Root Child host crash | DEVICE_VERIFIED | Dừng cưỡng bức host rồi mở lại bốn Snapshot V2 qua API. USB reset, timeout và child thoát có bằng chứng R02. |
| P3 · LLDB host crash | DEVICE_VERIFIED | Khôi phục phiên, dọn đúng forward hết hạn, xác minh stop report và không còn tracer. |
| P3 · LLDB timeout và PID thay đổi | DEVICE_VERIFIED | Kiểm hết lease, app thử thoát trong phiên, giữ report và attach/detach sau khi khởi động lại app với PID mới. |
| P3 · Root Child rút cáp vật lý kéo dài | DEVICE_VERIFIED | Bốn child đang chạy, USB gián đoạn 111,30 giây. Archive giữ SHA-256 và capture lại thành công. |
| P3 · LLDB rút cáp vật lý kéo dài | DEVICE_VERIFIED | Mất USB 102,47 giây khi debugger còn hoạt động. Stop report giữ SHA-256, tracer và forward đã dọn, attach/detach lại thành công trên transport mới. |
| Q01 · Regression cuối | DEVICE_VERIFIED | WSL Python 98/98, Windows 95 đạt và 3 skip native, Node 194/194, LLDB validator 9/9, native WSL và Chromium K40. |

### P0 · Quyền của backend và danh tính

- So sánh ba đường hiện có. ADB root xác nhận UID và context của bên đọc. Android vẫn áp dụng SELinux cho tiến trình UID 0. Linux gắn quyền gọi `process_vm_readv` với kiểm tra kiểu ptrace. Android Studio/LLDB dùng bản app có quyền debug và `run-as` thực thi trong UID của package. Quyền profiling chỉ cho truy cập counter theo chính sách của hệ điều hành. [AOSP SELinux](https://source.android.com/docs/security/features/selinux) · [Linux process_vm_readv](https://man7.org/linux/man-pages/man2/process_vm_readv.2.html) · [Android Debug](https://developer.android.com/studio/debug)
- Phép thử mới dưới đây xác minh `process_vm_readv` thật bằng backend Root App. Grant được giới hạn theo APK ghim SHA-256, UID ứng dụng và danh tính tiến trình. Hai app độc lập có dữ liệu chuẩn vẫn là điều kiện nghiệm thu cuối.

### Root App Reader R03

- R03 chạy qua `root_app_reader.py`, native target `root-app-reader-arm64` dùng source `debug_reader.c`, OwnedJobs và Archive V2. Server mặc định tắt chế độ. Host chỉ mở package do người vận hành cấu hình SHA-256, xác nhận APK base đã cài, UID riêng của user 0, ngữ cảnh root và hash helper. Native xác nhận UID, tên và start ticks quanh syscall. Kernel từ chối thì không có đường đọc thay thế. Backend không cần APK có cờ debug. Hỗ trợ APK đơn, package có UID riêng và ADB root đã được người vận hành cấp.
- Trên K40, ADB root có UID 0, context `u:r:su:s0`, SELinux Enforcing. Phép kiểm trước khi viết backend mở được `maps` và `mem` của PID 24362 nhưng không đọc nội dung; log `r03-permission-dec01.log`. Probe native sau đó thực sự đọc một byte mà không đưa byte đó vào evidence. Bản nghiệm thu đầu có SHA-256 `45c58b7b8948e6a7ca027c55b08231d368baba12a44bbdc9092aa2be36081bef`. Bản CMake ARM64 sau sửa mã lỗi probe có SHA-256 `f06cb18c8f17c4a6ff094d6eefca4e9ca74cf9e9f9649448c87323bfbe9a6c8b`.
- Chromium kiểm single `380803494e284dac8055545d5cb4dd54`, hai PID trong một nhịp `dfe40dda92974344920243eca96a6afc` và hai nhịp continuous `cb2204a6681849c79b1bbf7672a06d87`. Hai PID 24362/24441 của app thử hiện có, backend root đọc 29.360.128 B, đối chiếu trực tiếp 22.020.096 B của mapping mẫu. Cả 7/7 archive qua kiểm SHA-256 và đều chưa đầy đủ do byte budget. Hex đã mở vùng mẫu. Diff cùng PID so sánh 4.194.304 B và giữ riêng khoảng thiếu. Log `r03-root-chromium.log`, archive trong `evidence-r03-root-app-dec01/v2`.
- K40 kiểm PID sai package, start ticks lệch, timeout 10 ms, hủy và restart app thử. PID cũ 24362 bị từ chối trước khi capture. PID mới 29736 đọc lại 262.144 B. Log `r03-root-negative.log`.
- Benchmark 7 lượt trên K40 nhận khoảng 4,16 MB/s theo thời gian capture. p50/p95/p99 lần lượt 997,34/1.203,90/1.264,85 ms. Tổng ZIP 39.384.649 B. Giữ 4 MiB/PID và 64 MiB ZIP/phiên. P1 dùng khung 4 KiB, giới hạn stream tối đa 16 MiB cho capture 4 MiB, giải mã từng dòng hoàn chỉnh để tránh giữ bản sao của toàn bộ danh sách frame, giữ riêng phần thiếu và báo cáo coverage theo byte và mapping. Chưa đo RSS host riêng cho parser mới. Log `r03-root-benchmark.json`.
- Chromium với bản cuối trên transport 33 đọc qua hai APK đã có `org.ramlab.acceptance` và `org.ramlab.acceptance.second`, mỗi APK một UID và hai PID. Sáu phiên bật single, nhiều PID và continuous. 14/14 archive qua SHA-256, tổng 58.720.256 B nhận và 44.040.192 B đối chiếu. Tổng ZIP 78.719.004 B trên sáu phiên. Throughput 4,01 MB/s, latency p50/p95/p99 là 1.044,86/1.186,00/1.248,76 ms. Log `r03-root-chromium-final.log`, `r03-root-chromium-second.log` và `r03-root-benchmark-final.json`. Hai APK dùng cùng mã app thử với package riêng. Gate nghiệm thu trên hai ứng dụng độc lập có dữ liệu chuẩn vẫn mở.
- Regression sau thay đổi đạt WSL Python 103/103, Windows Python 100 đạt và 3 skip native, Node 194/194, LLDB validator 9/9, native WSL và CMake NDK ARM64. Chromium trên transport 38 qua Debug Reader `f8bde0a59140479fb849861f3f446654`, Perfetto `e63f26768b57489e88900b7210e48ac4` và ca hủy `2728888e48b643e79e618059d5cf17b1`, LLDB attach/detach `4e16ff839f574d2cbd88802f07415f22` và mở báo cáo ELF. Log `r03-legacy-browser.log`.

### P1 · Ngân sách 4 MiB và ảnh hưởng lên đích

- Phiên `9b51d2dff85942c8a2b1e50786962366` trên app debug PID 21094 công bố 11 archive, thu 46.137.344 B và xác minh 34.603.008 B dữ liệu mẫu. Cả 11 đều là snapshot chưa đầy đủ do byte budget. Giới hạn storage kết thúc job với `PARTIAL/storage_limit`; tổng ZIP đạt 61.821.881 B và SHA-256 từng archive khớp. Kết quả thử 4 MiB hỗ trợ giữ giới hạn hiện tại vì metadata cộng khoảng 1,36 MiB mỗi snapshot cho số mapping của app này.
- Theo dõi cùng PID và start ticks trong 8,14 giây idle rồi 18,36 giây capture. Trong 25 lần lấy mẫu, RSS của đích giữ ở 45.385 trang 4 KiB, bộ đếm CPU tick và minor/major fault không tăng. Đây là phép đo trên một app idle có vùng dữ liệu đã chạm trang. Chưa đánh giá độ trễ giao diện, workload hoạt động hoặc cold mappings. Log `final-debug-budget.log`.
- `owned_archive.py` kiểm tổng byte vùng bằng kích thước payload, từ chối trạng thái đầy đủ khi còn byte yêu cầu bị thiếu và kiểm hạn ZIP trước khi công bố. `owned_jobs.py` áp dụng phần ngân sách còn lại của phiên và ổ đĩa. Inspector giữ cả độ phủ byte và mapping đọc trọn, đồng thời tách các trạng thái theo vùng.

### P2 · Benchmark Root Child

- Phiên `34b69b46ebc14228872d0629e0d925b9` dùng ADB root, helper SHA-256 `fd6e87c8f848d7461c08a262b82ceee048f0ea7af6376a1c46fc1518e08bec07` và SELinux Enforcing. 36 nhịp cách nhau 1,5 giây với bốn child. Đối chiếu 144/144 snapshot (100%), 589.824 B thực nhận, 0/36 nhịp bỏ lỡ. Độ phủ 100% trong buffer đã đăng ký.
- Throughput payload 0,164 MB/s trong các cửa sổ capture và 0,0109 MB/s tính cả chờ giữa các nhịp. Latency p50/p95/p99 là 16,42/85,78/133,60 ms trước khi ghi ZIP. 1.182.939 B archive và 291.179 B manifest phiên. Số liệu này chỉ áp dụng cho Root Child.
- CPU trung bình của Python server khoảng 4,35% một lõi và idle 0% trong cửa sổ lấy mẫu. RSS host từ 32.215.040 B idle lên đỉnh quan sát 35.307.520 B. Trong 53,43 giây và 56 mẫu, helper dùng 0,85 giây CPU, RSS đỉnh 3.211.264 B. Mỗi child có RSS đỉnh 544.768 B và tăng CPU dưới độ phân giải bộ đếm 10 ms hoặc bằng 0. RSS từng tiến trình có thể gồm trang chia sẻ. Log `final-root-benchmark.log`.
- Lượt thử nhanh 1 giây với deadline tổng 0,65 giây dừng ở lượt 103 do timeout. Lượt benchmark 1,5 giây dùng deadline tổng 1,4 giây. Hai cấu hình ghi tại `session.json` của các phiên `8b6b0e6141c94c61877c4742bd414820` và `34b69b46ebc14228872d0629e0d925b9`.

### P3 · Gián đoạn máy chủ

- Root Child `c2ef5f38b19347eb88d413cb43d31326` mất máy chủ khi đang chạy. Quan sát helper và bốn child rời bảng tiến trình sau 0,33 giây. Khi chạy lại backend, job trả `PARTIAL/host_interrupted`, bốn archive giữ SHA-256 và lượt mới `70f5455fc49a49b9a608389633c9d027` đọc đúng 8.192 B. Log `final-root-crash.log`.
- LLDB trước khi sửa giữ ADB forward sau 27,50 giây dù tracer đã về 0. Sau khi sửa, phiên `a545c1d015b54a4c9bc8962f99e059bd` được khôi phục qua danh sách phiên khi hết lease. Sau 36,46 giây đã xác minh không còn forward, helper, staging hay tracer. Stop report giữ SHA-256 `c7e1a2b9d93dcc70d958c7c0c4d490b4e9569c6660ba58036106b2fd6585b03f`. Phiên mới `588d18c3d28e48348a3fd87773514195` attach/detach thành công. Log `final-lldb-crash-recovery.log`.
- LLDB `10bdab423805440a9c395ff5d8ced79f` hết lease và trả `TIMED_OUT/session_timeout`. Dừng app thử nghiệm khi LLDB đang attach trong `7e52a9bf4c4c41999d841c894bfdba14` trả `FAILED/debugger_exited`. Hai stop report giữ SHA-256. App khởi động lại chuyển PID 21094 → 24362. Phiên `ca9101d84e4c4a7c9e8d69ba8d7fb1f2` attach/detach thành công và qua kiểm cleanup. Log `final-lldb-exit-timeout.log`.
- Phiên dành cho ca rút cáp `eefe9b00ed7a48bb88248d02e369415d` đã attach trên transport 24. ADB giữ kết nối trong cửa sổ chờ 40 giây. LLDB đã detach và xác minh dọn forward. Log `final-physical-lldb.log`.
- Ngày 2026-12-01, LLDB đã attach phiên `ecc1a054e9ee4684bef76217a21a8748` trên transport 25 trước khi rút cáp. ADB và danh sách USB hiện diện của Windows đều mất K40. Máy trở lại trên transport 26. Script thử dừng vì truy vấn PowerShell trả mã 1 khi lớp thiết bị không có mục hiện diện, khiến backend kết thúc với checkpoint `host_interrupted`. Vì vậy ca này chưa xác minh đủ thời lượng và trạng thái `transport_lost`. Đã sửa truy vấn trong script thử để danh sách rỗng được đọc bình thường.
- Sau lần rút cáp đó, Lab mở lại stop report với SHA-256 `c59312b9b69b8b4e100aff9f2ba88bffbf4dac4ac2f6aac682b64ef104ee2b81` khớp giá trị đo khi máy còn ngắt kết nối. Xác minh helper đã thoát, ADB forward đã dọn và tracer của PID 24362 về 0. Phiên mới `ace84e42c8d34a2ab81c511dde47dfbd` attach/detach thành công. Log `final-physical-lldb-dec01.log` và `final-physical-lldb-reconcile.log`.
- Root Child `479c18c8e6914fb8992a0ef0a36d394d` chạy trên transport 27 và lưu snapshot trong cửa sổ thử. Job đã hủy, helper tạm đã gỡ và ADB đã trả về UID 2000 trước lần mất kết nối kế tiếp. Chưa quan sát ngắt cáp khi Root Child đang capture. Log `final-physical-root-dec01.log`.
- Root Child `3c1c19b7f81f4032b13347678e70f172` chạy liên tục với bốn child khi người vận hành rút USB. Windows và ADB xác nhận mất kết nối 111,30 giây, transport 33 → 34. Job trả `PARTIAL/transport_lost`. Bốn archive xác minh trước khi rút vẫn khớp SHA-256. Không còn helper cũ hoặc ADB forward. Phiên mới `e870467e675840d9af6d60e3d46575ef` đọc đủ 8.192 B. Log `r03-final-physical-root.log`.
- Lượt LLDB `94279c2c2073443a8d4c6580754968dc` ghi `FAILED/debugger_exited` trước mốc rút cáp. Khi K40 trở lại ở transport 37, PID 2142 đã thoát, không còn forward hay helper của phiên, và stop report giữ SHA-256 `70b71fe4af05208214bfdb79095c4705be6e5ee5a56385b0769b307b9b83775e`. Lượt này xác minh giữ evidence nhưng chưa kiểm mất USB trong phiên còn hoạt động. Log `r03-final-physical-lldb-repeat.log`.
- Lượt LLDB `84bef6b1acee4a01af9c6fcdb7aba7d8` dùng process thử nghiệm đang ở foreground (PID 10303). Khi rút cáp, Windows và ADB cùng mất thiết bị trong 102,47 giây. Phiên trả `DISCONNECTED/transport_lost`. Transport 37 → 38, stop report giữ SHA-256 `14b912d29d41583fc7b1f61d4b370ede0c9b33db403ef7633759782550eb79a0`, tracer về 0, không còn forward hay helper. Phiên mới `a3a6c9484a424b53b245dfeb88561afc` attach/detach thành công. Log `r03-final-physical-lldb-foreground.log`.

### Regression cuối và build

- Build lại ba executable với CMake, NDK r27d, API 24. `readelf` xác nhận root helper là ELF64 AArch64 PIE. Bản rebuild ở đường dẫn WSL mới có SHA-256 root helper `b28237bbfb0d6a67dfd335535cbb779c0968e658dbafca4c7f264f2b05a95ef5`. Benchmark dùng bản đã xác minh từ R02 cùng source native. Native WSL đối chiếu 8.192 B từ hai child và kiểm child thoát, giữ PID chưa reap và cleanup.
- Chromium 156.0.8078.4 PASS trong `final-browser.log`. Job debug `4b9dd3176eb64b638d6ff76fba5c4bfc` qua Archive V2, Hex và Diff, có coverage byte 0,2686–0,2687% của mapping mang cờ đọc và coverage mapping trọn khoảng 0,0457%. Perfetto `c829f37226eb487799de237af9159f4d` thu 20 mẫu/2 tiến trình. Hủy phiên `378a913ea6254c6194f8012dcddfc3fd` đã xác minh cleanup. LLDB `2be5e2af1a8343909173c0deea65474d` qua attach/detach. Chromium cũng mở ELF Inspector.
## Full Readable và Archive V3

Đo ngày 2026-12-01 trên Redmi K40 Gaming, Android ARM64, với thay đổi từ base `aba694a1`.

| Gate | Trạng thái | Kết quả |
|---|---|---|
| Full Readable và giới hạn capture | DEVICE_VERIFIED | Chạy hai PID trong hai nhịp. 16 MiB/PID/nhịp. Cả bốn lượt ghi `PARTIAL/byte_budget`. |
| Truyền dữ liệu và Archive V3 | DEVICE_VERIFIED | ADB hex frame có offset và CRC32, giải mã qua file tạm. Cả bốn ZIP giữ đủ payload, metadata và SHA-256. |
| Native ARM64 | DEVICE_VERIFIED | Helper v2 qua build NDK r27d, so hash khi triển khai và capture trên K40. |
| Inspector và Diff | DEVICE_VERIFIED | Chromium mở Hex theo offset, so sánh hai snapshot V3 cùng PID. Kiểm tra V1/V2 qua regression. |
| Danh tính APK split | TESTED | Test parser và đối chiếu đúng tập file. Chưa thử APK split trên thiết bị. Shared UID và isolated UID bị loại. |
| FULL_READABLE thực tế trên hai app độc lập | BLOCKED | Cần hai codebase Android được phép, ground truth độc lập và ít nhất một bản không debuggable. Ca hiện tại dùng app Lab có dữ liệu đối chứng. |
| Benchmark mở rộng | TESTED | Có CPU và RSS host, RSS helper, tốc độ và latency trên một app Lab. Chưa có workload hoạt động, so sánh 16/64 KiB hoặc số đo ảnh hưởng lên app đích. |

- Phiên `fde3eefffebc4335b9fa165448a72e94` dùng SHA-256 helper `3f73f94fe33e13a5c5e82121a5bdbf4ad6a893c8e81105a1d85062d69dad6240`. Nhận 67.108.864 B, đối chiếu 12.582.912 B, không bỏ nhịp. Mỗi PID có khoảng 15,02–15,14 GB ánh xạ và 1,56–1,61 GB có cờ đọc. Coverage byte theo cờ đọc khoảng 1,04–1,07% ở budget này. Số byte kernel có thể đọc ngoài phạm vi thử chưa xác minh.
- 72.886.539 B tổng ZIP. Throughput 7,81 MB/s tính trên thời gian capture và giải mã, trước ghi ZIP. p50/p95/p99 2.158,86/2.193,08/2.194,46 ms (4 mẫu). CPU host 13,42% một lõi tính trên cửa sổ toàn lượt Chromium. RSS host idle 39.632.896 B, đỉnh lấy mẫu 43.274.240 B. RSS native đỉnh 3.344 KiB từ 8 mẫu. Log `%LOCALAPPDATA%/RAMLabTools/full-v3-benchmark.json` ghi SHA-256 từng archive; ZIP nằm trong `evidence-full-v3-final/v2/<session>`.
- K40 dùng page 4 KiB. Native giới hạn mỗi lần đọc ở cùng page và so fingerprint, độ dài của inventory đầu/cuối. Khi một mapping lỗi hoặc trả short read, helper giữ prefix, ghi phần đuôi thiếu và tiếp tục mapping sau. Còn thiếu thử đọc lại các page sau khoảng trống trong cùng mapping. Fingerprint có thể bỏ qua thay đổi đã tự trở về trạng thái cũ trong khoảng capture. Kế hoạch 16/64 KiB cần benchmark riêng nếu gom nhiều page vào một syscall.
- Pha nhận ADB spool hex vào đĩa. Pha giải mã duyệt từng dòng hoàn chỉnh sau khi nhận, ghi trực tiếp sang file payload. Chưa đo wire binary hoặc decode đồng thời với nhận dữ liệu. Tải ZIP và Diff làm việc theo khối. Hex xác minh hash archive trước khi đọc offset.
- Các ca frame sai, archive hỏng, vượt giới hạn, đổi start ticks, cancel và lỗi transport được kiểm ở regression. Còn mở ca mapping đổi thực tế, host crash trong Full mode, USB disconnect Full mode, APK split thực tế và các ca thuộc hai app độc lập.
- Regression đạt WSL Python 105/105, Windows 102 đạt và 3 skip native, Node 194/194, LLDB validator 9/9 và native WSL. Chromium K40 kiểm lại Debug Reader, Perfetto capture/cancel, LLDB attach/detach và mở ELF sau khi đưa ADB về UID 2000. Log `full-v3-legacy-chromium.log`.

## Danh mục và đăng ký Root App Reader

| Gate | Trạng thái | Bằng chứng |
|---|---|---|
| Danh mục Android user 0 | DEVICE_VERIFIED | K40 transport 42 trả 238 package gồm 232 hệ thống và 6 bên thứ ba. Có 37 mục mang UID dùng chung. Chromium kiểm bộ lọc và tìm kiếm. |
| Đăng ký, xác minh, restart, hủy đăng ký | DEVICE_VERIFIED | Duyệt SHA-256 của APK thử trong Chromium rồi đăng ký. Sau restart, xác minh và probe lại được hai PID. Sau khi hủy, probe và capture trả HTTP 400. Origin ngoài loopback trả 403. |
| Full Readable, V3, Hex và Diff | DEVICE_VERIFIED | Chromium kiểm đăng ký và single nhiều PID ở phiên `cb51a05ac963444493e1eb4dd2f85e0e`. Phiên `07903b6c82f3495cad2da5db2c3bd175` có hai PID, hai nhịp, bốn archive V3 và 16 MiB payload. SHA-256, Hex theo offset và Diff cùng PID đã qua. Các snapshot bị giới hạn byte budget. |
| Split APK và APK thay đổi | TESTED | Python kiểm bộ base/split, digest đổi, UID dùng chung, thiết bị khác, registry lỗi và quyền sau hủy. Chưa đăng ký app split hay thay APK trên K40. |
| Nhãn, icon và certificate | IMPLEMENTED | Có package name dự phòng, thông tin version từ Package Manager và số APK khi chọn package. Icon và SHA-256 chứng chỉ ký chưa được thu. |

Log `%LOCALAPPDATA%/RAMLabTools/root-registry-chromium.log` và `root-registry-continuous.log`. Evidence ở `evidence-root-registry/v2/<session>`. Registry nằm ngoài repo. Regression WSL Python 107/107, Windows 104 đạt và 3 skip native, Node 194/194, LLDB validator 9/9, CMake ARM64 và native WSL.

## Review APK và đăng ký không cần pin package

| Gate | Trạng thái | Bằng chứng |
|---|---|---|
| Danh mục và metadata | DEVICE_VERIFIED | Chromium 156 trên K40 transport 42 khớp đủ 238 package Android user 0. Kiểm đường dẫn, dung lượng và SHA-256 qua ADB với một APK hệ thống 30.595.587 B và bộ base + hai split của Google Play Services for AR tổng 51.686.208 B. |
| Xác nhận và lưu registry | DEVICE_VERIFIED | Chromium đăng ký hai package trong một tiến trình server khởi chạy không có pin package hay file approval. Registry ghi hai xác nhận. Restart cùng thư mục output giữ cả hai đăng ký. Hủy một đăng ký qua UI thành công. |
| Phạm vi backend | DEVICE_VERIFIED | Hai package trên hiển thị `REGISTERED`, `VERIFIED`, `UNSUPPORTED`. Route probe trả HTTP 400 và nút raw bị khóa. App Lab có phê duyệt riêng qua probe ở hai PID. Single tạo hai archive V3 đã kiểm SHA-256, 8 MiB payload, phiên `65a1dddaade743d9aa55dd507a28022c`. Capture liên tục trên hai PID, hai nhịp tạo bốn archive và 16 MiB payload. Kiểm SHA-256, Hex và Diff cùng PID trong phiên `a8bb54121e8f4906bacaec57fc45ae95`. |
| Lab-level Raw Reader Authorization | IMPLEMENTED · DEVICE_RE-ACCEPTANCE PENDING | Bản cập nhật ở branch này thêm quyền cho phép Lab thử đọc theo thiết bị/user/package trong registry. Đây không phải quyền Android/kernel. Không cần khai báo package mới qua CLI. |
| Kernel access theo PID | IMPLEMENTED · DEVICE_RE-ACCEPTANCE PENDING | Sau raw authorization, backend dùng native `process_vm_readv` probe từng PID. Kernel/SELinux vẫn quyết định kết quả. Chưa chạy lại luồng mới trên K40 ở commit này. |
| APK thay đổi hoặc gỡ trên K40, USB reconnect, kernel từ chối với app đã được duyệt | TESTED | Regression backend kiểm APK đổi, quyền khi thiếu approval, transport và mã lỗi helper. Các ca thay/gỡ APK, reconnect và kernel từ chối với app Lab chưa được chạy lại trên K40 trong lượt này. |

Log nằm ở `%LOCALAPPDATA%/RAMLabTools/root-review-registration.log`, `root-review-approved-single.log` và `root-review-approved-continuous.log`. Snapshot K40 ở `evidence-root-review-v2/v2/<session>`.

Regression của lượt này đạt Python WSL 107/107, Python Windows 104 pass và 3 skip native, Node 194/194, LLDB validator 9/9, CMake ARM64 và native WSL 8.192/8.192 byte. Chromium E2E Root App Reader đạt. Lượt Chromium legacy dừng ở bộ chọn Debug Reader khi K40 đang ở ADB UID 0. Chưa xác nhận lại toàn bộ luồng Debug Reader, LLDB và Perfetto bằng Chromium trong lượt này.


## Runtime Raw Reader Authorization — implementation branch

- **Lab-level raw authorization: IMPLEMENTED.** A package must first be discovered, reviewed and registered. A separate Dashboard action, **Cho phép Lab thử đọc RAM**, stores a per-device/user/package authorization and timestamp in the persistent registry. This is permission for RAM Snapshot Lab to attempt the existing reader; it does not grant Android/kernel permission, change SELinux or guarantee access.
- **External package pins: no longer required for newly registered packages.** The registry supplies the currently registered base/split APK digests to RootAppReader. Legacy `--root-app-package` and `--root-app-approvals` remain optional compatibility inputs.
- **Runtime identity and APK revalidation: IMPLEMENTED.** Before target discovery/capture, the backend rechecks device identity, package, Android user 0, UID, version and the full installed APK SHA-256 set. Package removal, UID/version change or APK digest mismatch invalidates verification and revokes the Lab-level raw authorization.
- **PID selection after probe: IMPLEMENTED, device re-acceptance pending.** The one-byte `process_vm_readv` probe is advisory, not a selection gate. A PID with verified package UID and unchanged start ticks remains selectable when the sample probe returns `read_failed`, `permission_denied`, `unsupported` or `timeout` (after a fresh start-ticks check); the actual capture makes the mapping-level decision.
- **Attempt every mapping: IMPLEMENTED in Root App Reader V3, device re-acceptance pending.** Native capture attempts every mapping in the verified `/proc/PID/maps` inventory, including mappings without an `r` flag. Mapping-level faults/short reads are recorded as missing or partial for that mapping and the reader continues to later mappings. Explicit process-level `EPERM`/`EACCES` stops that PID with `permission_denied`. No SELinux or kernel policy is changed.
- **Helper migration: REQUIRED.** Rebuild, install and SHA-256 pin `root-app-reader-v3`; V1/V2 helpers are rejected for this capture behavior.
- **Revocation: IMPLEMENTED.** The Dashboard can revoke the Lab-level authorization. See the final V3 acceptance section for revocation of active sessions.
- **Acceptance still required:** run the Python registry/reader/decoder tests, full backend/Node/native/Chromium regression, then test on K40 with one newly registered app that has no legacy CLI pin and a freshly installed V3 helper. Verify register → raw-authorize → select a PID despite a failed one-byte probe → attempt readable and non-`r` mappings → continue after a mapping-level fault → stop the PID on explicit `EPERM`/`EACCES`. Also test APK change, shared UID rejection, revoke and restart persistence. Until those runs pass, this behavior is IMPLEMENTED but not DEVICE_VERIFIED.

## Nghiệm thu Attempt All Memory Mappings

Ngày 2026-12-01, Redmi K40 Gaming ARM64 qua USB transport 43, ADB UID 0, SELinux Enforcing. NDK r27d build helper ELF ARM64. SHA-256 khớp trên host và thiết bị: 8572a95551c90811208ef02902672c413dc56f6900d8982d80794273caf00f85. Helper trả root-app-reader-v3 từ kiểm tra phiên bản. Khôi phục và kiểm lại SHA-256 helper trước đó sau mỗi lượt.

| Gate | Trạng thái | Bằng chứng |
|---|---|---|
| Quick và Full Capture qua Chromium | DONE | App Lab đã được phê duyệt riêng, hai PID. Quick phiên 5ac23c530a9f40f29d54d62ca1dbfa68 thu 524.288 B trong hai archive V2. Full phiên 5aca8c02ec1640fb9ac97bf7b9bba05d thu 33.554.432 B trong bốn archive V3, hai nhịp và không bỏ nhịp. Inspector xác minh hash, đọc Hex theo offset và Diff cùng PID. Các archive đều thiếu dữ liệu do byte budget. |
| Thử mapping không có cờ r và tiếp tục sau EFAULT | DONE | APK thử nghiệm do Lab quản lý đặt trang PROT_NONE giữa hai vùng có mẫu byte xác định theo PID và offset. Cả sáu snapshot báo EFAULT đúng trang và đọc mapping kế tiếp. Đối chiếu 4 KiB thực nhận ở mỗi vùng mẫu đã capture. Quick phiên b2a56128f0dd469a8e5968ba71ad3860, Full phiên 444f70ebfda740bdb8cdc4972fa8fc64. Hai PID có 2.510 và 2.511 mapping, Quick thử 3 mapping/PID và Full thử 4 mapping/PID/nhịp. |
| Đăng ký và cấp quyền thử trên Dashboard | DONE | Chạy server với SHA-256 helper và không cấu hình pin package. Đăng ký và cấp quyền thử cho APK Lab qua Dashboard, rồi xác minh Quick c0582cfc5f87416aabbbc3ecf5fa9d91 và Full fbb23816c3034d82a693f94027cf8c0b có kết quả giống ca guard page trước. Sau khi cài lại cùng APK, UID đổi từ 10202 sang 10203. Registry tự thu hồi quyền đã lưu khi nhận ra UID đổi. Ca độc lập giữ nguyên APK đang cài xác minh quyền tồn tại qua restart server và thu hồi thủ công từ Dashboard. |
| Probe advisory, short read, dừng PID và tiếp tục nhịp | PARTIAL | Backend regression kiểm timeout sau khi xác minh lại start ticks, lỗi probe, PID reuse, frame prefix, quyền bị từ chối, bỏ qua PID đó ở nhịp sau và tiếp tục PID còn lại. Chưa có phiên K40 mà probe thất bại hoặc kernel trả EPERM/EACCES cho một PID đã được phê duyệt. |
| Mapping không có cờ r nhưng trả byte | BLOCKED | Chưa có mapping của app Lab cho phép process_vm_readv trả byte khi không có cờ r. Cần kernel/thiết bị và app kiểm thử cho kết quả này trong cơ chế cấp quyền hiện hành. Decoder giữ cờ mapping và byte thực nhận. |
| Regression | PARTIAL | Python WSL 112/112, Windows 109 pass và 3 skip native, Node 194/194, LLDB report validator 9/9. Native WSL đối chiếu đủ 8.192 B, CMake ARM64 build thành công. Chromium E2E cho Root App Reader đã chạy. Chưa lặp lại LLDB live trên K40, ca rút USB, APK thay đổi hoặc lỗi transport trong bản V3. |

Evidence local ở %LOCALAPPDATA%/RAMLabTools/evidence-root-v3-all-maps/v2 và evidence-root-v3-guard-page/v2. Log root-v3-all-mappings.log, root-v3-guard-page.log, root-v3-guard-page-runtime.log và root-v3-revoke-same-install.log. Lượt runtime lưu archive ở evidence-root-v3-guard-page-runtime/v2.

## Nghiệm thu cuối Root App Reader V3

Redmi K40 Gaming ARM64, ADB UID 0, SELinux Enforcing. Chromium 156. NDK r27d build lại cả bốn helper ARM64. Helper trả root-app-reader-v3, SHA-256 host và thiết bị 8572a95551c90811208ef02902672c413dc56f6900d8982d80794273caf00f85. Evidence và APK thử nghiệm nằm ngoài repo dưới %LOCALAPPDATA%/RAMLabTools.

| Gate | Trạng thái | Kết quả hoặc điều kiện còn thiếu |
|---|---|---|
| P0 — Độ phủ | DEVICE_VERIFIED cho ca giới hạn budget | Phiên Full 505009fdc8934d0abedfd75c30eb55d4 có hai PID và hai nhịp. Mỗi PID có 2.514 mapping, 2.207 có cờ r. Thử 4, đọc trọn 2, đọc một phần 1, EFAULT 1, chưa thử 2.510. Nhận 8.388.608 B trên 15.040.716.800 B ánh xạ (0,05577%), đọc trọn 0,07955% mapping. Có 1.564.368.896 B mang cờ r. Thiếu 15.032.328.192 B, gồm 14.500.700.160 B ở mapping chưa bắt đầu. Bốn archive báo byte_budget. Byte mẫu của app khớp trước và sau trang bảo vệ. Chưa đo độ phủ toàn bộ phần kernel cho đọc. |
| P1 — Khoảng trống và short read | PARTIAL | Trang PROT_NONE tạo một VMA riêng trên K40. Đã kiểm dữ liệu ở mapping sau EFAULT. Unit test giữ prefix thật và xác nhận khoảng thiếu chính xác. V3 mô tả prefix liên tục mỗi mapping. Phần sau EFAULT trong cùng mapping chưa được thử. Ca short read và mapping đổi thực tế cần đối chứng trên thiết bị. |
| P2 — Thống kê và integrity | DEVICE_VERIFIED | Inspector kiểm exact missing ranges, offset và kích thước payload. Manifest và capture_stats phải khớp bảng mapping. Ca sửa metadata và tính lại SHA-256 vẫn bị validator từ chối. |
| P3 — Kernel denial | PARTIAL | Đã tái hiện EFAULT cho từng mapping. Ca giới hạn quyền thực thi riêng trên K40 bỏ capability ptrace của tiến trình gọi helper, giữ SELinux Enforcing. Hai PID Lab đều xác minh danh tính thành công rồi trả mã từ chối 77 ở probe và capture, 0 byte. Regression kiểm giữ prefix, bỏ PID bị từ chối ở các nhịp sau và tiếp tục PID khác. Chưa có phiên scheduler trộn PID được phép và PID bị từ chối thực tế. |
| P4 — Hai app độc lập | DEVICE_VERIFIED | App nhiều PID dùng vùng anonymous có trang guard. App release org.ramlab.coverage có codebase riêng, dùng mapping file chỉ đọc và APK split config.en. K40 từ chối run-as vì không debuggable. Quick 3db9971e7a6a44109263e36c729351e0, Full Continuous 194e138d85a042dca61aa91390db8a99. Mẫu 4.096 B khớp ở cả ba snapshot, Diff cùng PID đạt. Full thu 8.388.608 B trên 14.995.800.064 B ánh xạ mỗi nhịp (0,05594%). |
| P5 — Thu hồi và registry | DEVICE_VERIFIED cho thu hồi trong phiên | Chromium thu hồi khi Full đang WAITING sau nhịp 1. Phiên df9d13c0019044478760c19b8b40fee8 kết thúc CANCELLED và hai archive giữ nguyên SHA-256. Đăng ký không cần CLI pin. Registry vẫn xác minh được cùng thiết bị sau adbd restart và transport 42 → 45. Cài cập nhật base và split version 1 → 2 giữ UID 10211 nhưng thu hồi quyền cũ. Restart và gỡ/cài lại làm đổi UID đã được kiểm ở lượt trước. |
| P6 — Regression và phục hồi | PARTIAL | Python WSL 116/116, Windows 113 pass và 3 skip, Node 194/194, LLDB validator 9/9, ARM64 và native WSL. Chromium kiểm LLDB live 09299ee092ac4e63813e771347887d93, Perfetto record/cancel, Debug Reader và ELF/DWARF. Mở lại 8 archive V3 lịch sử. K40 trả storage_limit ở a36bdd059ef743b1bf381d6b880b918b, timeout ở cf57d816bb0849199a8f650263f381b1 và process_changed với start ticks cũ ở 8ce8e6bfb3e548c0ac5812f771b72379. Tắt host trong nhịp Full thứ hai của 54c03d520cf04373b211d3ec4a5b4d41, reload PARTIAL giữ nguyên SHA-256 c9c6aff5d475704ea6966ad6b3858dd6994b6d5e73715008ad1a8861eef1cbbb. Kiểm dọn staging quá hạn bằng cách chỉnh tuổi spool riêng của phiên thử. Rút USB vật lý trong Full và process restart thực trong Full chưa được chạy. |
| P7 — Triển khai | DEVICE_VERIFIED | K40 giữ helper V3 từ bản build cuối, đúng SHA-256, ownership 0:700. Backend hiện tại xuất lỗi nêu V3 khi sai phiên bản hoặc digest. Đã kiểm giao thức qua Chromium, không còn helper/test app hay forward chạy từ lượt nghiệm thu. |


Evidence ở các thư mục evidence-root-v3-final-revocation/v2, evidence-root-v3-final-release-pass/v2 và evidence-root-v3-final-recovery/v2. Các log root-v3-final-revocation.log, root-v3-final-release-pass.log, root-v3-final-recovery.log, root-v3-final-denial.log, root-v3-final-apk-lifecycle.log và root-v3-final-legacy.log nằm ngoài repo.

## Chốt Root App Reader theo phạm vi kiểm thử

| Gate | Trạng thái | Bằng chứng và giới hạn |
|---|---|---|
| P0 — Coverage có dữ liệu chuẩn | DEVICE_VERIFIED | Hai PID của Lab, mỗi vùng mẫu 3.145.728 B. Đã thử cả vùng mẫu, 3.141.632 B/PID khớp từng byte, 4.096 B/PID trả EFAULT, 0 B trong vùng mẫu chưa thử. Toàn tiến trình vẫn giới hạn budget 8 MiB/PID và có mapping chưa thử. Phiên 324ea669316f454e8255728524d24555. |
| P1 — Archive rời và lỗi VMA | TESTED và DEVICE_VERIFIED theo lớp | V4 fixture ghi hai đoạn trong cùng mapping và khoảng giữa chính xác. Chromium mở Hex tại 1006, Diff so 4 byte, đổi 1, còn 4 byte không biết. Unit tests kiểm tương thích V3 và từ chối đoạn chồng. Native V3 giữ prefix và dừng VMA khi EFAULT. Short read được kiểm bằng frame fixture và syscall thực trên K40. Fixture tự đọc một VMA file-backed hai trang với file chỉ dài một trang. Yêu cầu 8.192 B, trả đúng 4.096 B đối chứng, 4.096 B còn lại không thay đổi trong buffer đích và tail báo EFAULT. Native reader V3 vẫn giới hạn mỗi syscall trong một trang. Ca K40 tự đổi quyền trang ở 102ff000 khi Full đang đọc. Helper trả mã 76 và decoder phân loại mapping_changed. Đã nhận 33.554.432 B qua CRC, kiểm kê ban đầu 2.506 mapping. |
| P2 — Mixed PID kernel denial | DEVICE_VERIFIED | Phiên 9f1902eab96a46daa49f7824a08eaa90 trên hai PID Lab. Harness giảm capability ptrace chỉ cho PID B, không đổi SELinux. PID B trả permission_denied, 0 B và bị bỏ qua ở nhịp 2. PID A có 2 archive qua SHA-256 và đối chiếu mẫu. Hash archive công bố đầu tiên giữ nguyên. Phiên PARTIAL. |
| P3 — USB vật lý | Ngoài phạm vi nghiệm thu theo yêu cầu | Người vận hành bỏ ca rút cáp. Không chạy gián đoạn USB trong Full Capture. Ca adbd restart chỉ xác minh transport và registry. |
| P4 — Process restart | DEVICE_VERIFIED | Phiên 324ea669316f454e8255728524d24555 lưu 2 archive, process cũ thoát và trả process_changed ở nhịp 2. Quét lại thấy PID/ticks mới và thu hai archive mới trong 0b096c8f90a7431481861a2d5513c527. SHA-256 archive cũ giữ nguyên. PID reuse xác minh bằng test start ticks sai và Diff từ chối sai identity. |
| P5 — Authorization | DEVICE_VERIFIED | Phê duyệt backend bắt buộc cho capture. Regression từ chối đăng ký tự cấp raw và từ chối quyền registry cũ nếu bỏ phê duyệt máy chủ. Chromium K40 kiểm cả hai lớp trước ca restart và mixed PID. Lượt trước đã kiểm thu hồi trong phiên, UID và APK update. Regression mới xác minh start phải chờ khi revoke đang ghi registry, rồi bị từ chối và giải phóng khóa thiết bị. |
| P6 — Regression | TESTED | Python WSL 118/118, Windows 115 pass và 3 skip, Node 194/194, LLDB validator 9/9, Archive V1/V2/V3 và V4 fixture. Chromium K40 kiểm Debug Reader continuous 21ebde78dd5f4168bd60c993a8838dd3, LLDB live e80e2bab632f41ebb6bf7ef7f44c25f7, Perfetto record/cancel và ELF/DWARF. Native WSL Root Child đối chiếu 8.192 B. |
| P7 — Helper cuối | DEVICE_VERIFIED | Clean build NDK ARM64 cho cả bốn helper. K40 giữ root-app-reader-v3 cùng SHA-256 8572a95551c90811208ef02902672c413dc56f6900d8982d80794273caf00f85. ADB UID 0, SELinux Enforcing. Smoke test Chromium mở Dashboard và thấy hai PID đã qua probe của package Lab. Không có ADB forward hoặc tiến trình helper chạy sót. |
| P8 — Tài liệu | DONE | README cập nhật phạm vi, build, quyền, archive, thu hồi và quy trình rút USB. Bảng này ghi rõ evidence và ca còn thiếu. |

Evidence dưới %LOCALAPPDATA%/RAMLabTools. Log root-v3-restart-owned.log, root-v3-mixed-owned.log, root-v4-sparse-ui.log, root-v3-completion-mapping-change.log, root-v3-completion-legacy.log và root-v3-closeout-dashboard.log. Ca Debug Reader regression đạt 6,76 MB/s, latency p50/p95/p99 617/665/670 ms, 6 snapshot, 0 nhịp bỏ lỡ. Đây là số đo Debug Reader.

Log short read: root-v3-completion-kernel-short-read.log, ngoài Git. SHA-256 fixture ARM64 trên host và thiết bị: b95882660a91e425c4a480c63e0ec49777bd841b41d725c4f7d7420c16bf8696. Đã gỡ fixture sau ca kiểm.

## Nghiệm thu Dynamic Incremental Snapshot Storage

2026-12-01. Kho hoạt động sau bước decode, với đường ghi Full ZIP hiện tại và lựa chọn Incremental riêng. Quyền Reader, ngân sách đọc và phạm vi dữ liệu qua USB giữ nguyên.

| Gate | Trạng thái | Bằng chứng |
|---|---|---|
| Dữ liệu hợp lệ trên K40 | DEVICE_VERIFIED | Chromium 156, app Lab org.ramlab.acceptance qua hai lớp phê duyệt, phiên cb404bf0555f4e4fb2f9501304af8ef6. Hai snapshot 262.144 B. Baseline có một khối nén và mã hóa 319 B. Nhịp sau tái sử dụng 262.144 B payload, không ghi khối mới, ghi 102.013 B manifest nén/mã hóa. Đối chiếu mọi byte tải xuống và SHA-256 eca3b22022b7b9c3f1afc6b0650ddd2b91b113b66101f82512980ff31a9743a0. Diff báo 262.144 B đã đối chiếu, 0 byte đổi và 15.021.940.736 B chưa biết. Sau restart, mở lại lịch sử và Hex thành công. |
| Khôi phục ở từng thời điểm, mapping và format | TESTED | Các manifest độc lập giữ mapping hiện tại và khoảng trống. Kiểm mapping mới, mất, đổi kích thước, đổi quyền và địa chỉ tái sử dụng có dấu hiệu khác backing. Fixture V4 dùng cùng payload ở hai bộ offset khác nhau. Diff chỉ so byte tại địa chỉ xuất hiện trong cả hai. ZIP V1–V4 vẫn mở theo giới hạn import cũ. |
| Hết đĩa, host crash, integrity và quản lý lịch sử | TESTED | Ép SQLite trả SQLITE_FULL, kill tiến trình trong transaction, sửa manifest và sửa khối Zstandard. Snapshot công bố trước đó còn nguyên. Đã kiểm phục hồi checkpoint khi thiếu session.json, xem trước retention, xóa các khối không còn tham chiếu, xác thực khóa AES-256-GCM, hủy khi ghi và reserve đĩa. Host crash mô phỏng bằng kill tiến trình. Chưa cắt điện phần cứng. |
| Dung lượng tăng dần | TESTED | Bốn snapshot tổng hợp 1/4/8/16 GiB. Khôi phục và đối chiếu từng byte bằng nguồn phát lại, kiểm SHA-256 toàn payload. Benchmark Windows và WSL chạy hết. |
| Regression | TESTED | Python WSL 128/128, Windows 125 pass và 3 skip native, Node 194/194, LLDB report validator 9/9 và Chromium K40. |

### Benchmark WSL

Dữ liệu tổng hợp dùng pool 64 khối với nửa mỗi khối lặp, có một khối thay đổi ở mỗi thế hệ. Dùng benchmark_snapshot_store.py, Zstandard level 3, kho SQLite trên đĩa WSL, không bật mã hóa trong phép đo này.

| Snapshot | Ghi (giây / MiB/s) | Khôi phục (giây / MiB/s) | CPU ghi / khôi phục (giây) |
|---:|---:|---:|---:|
| 1 GiB | 3,32 / 309 | 2,57 / 398 | 3,24 / 2,57 |
| 4 GiB | 13,28 / 308 | 11,50 / 356 | 13,27 / 11,50 |
| 8 GiB | 24,40 / 336 | 24,78 / 331 | 24,38 / 24,66 |
| 16 GiB | 56,28 / 291 | 49,88 / 328 | 56,24 / 49,87 |

RSS đỉnh 91,29 MiB, gồm pool dữ liệu tổng hợp 64 MiB. Kho sau bốn snapshot chứa 29 GiB logic, 64 MiB payload duy nhất, 33.558.720 B khối nén và file SQLite 34,90 MiB. Tiết kiệm 99,88% theo kích thước file SQLite trên mẫu lặp này. Không ngoại suy tỷ lệ đó sang RAM thực tế. Kiểm kê xử lý các thay đổi có thể quan sát tại từng snapshot. Hai mapping trùng địa chỉ, thuộc tính và backing giữa hai thời điểm có thể không phân biệt được nếu VMA đã bị giải phóng rồi tạo lại ở giữa. Dữ liệu chưa đọc luôn được báo thiếu.

Log ngoài Git trong %LOCALAPPDATA%/RAMLabTools gồm incremental-scale-v1.log, incremental-scale-final.log, incremental-k40-final.log và incremental-k40-reopen.log. Key thử và snapshot thực nằm ngoài repository.

## Follow-up — Terminal access states and incremental database quota

- IMPLEMENTED: Root App Reader treats explicit permission denial and unsupported access as terminal probe outcomes. The Dashboard and scheduler reject those targets. The scheduler does not retry terminal targets within the session and stops when none remain. The independent approval gate is unchanged.
- IMPLEMENTED: Optional database file size quota for incremental storage, enforced with SQLite page limits in snapshot write transactions. Existing snapshots are not automatically deleted. The quota covers the main SQLite database only, not rollback journals, staging files or exported ZIPs. Existing capture size, duration and target limits remain unchanged.
- Regression cases added for terminal probe results, early scheduler termination, database quota rollback and reading previously committed data after lowering the quota.
- Verification status: source changes and regression cases added; full repository regression and Android device acceptance remain pending. This update does not establish full-process or unrestricted application memory access.

## Tích hợp Dynamic RAM Snapshot Lab

Nhánh tích hợp bắt đầu từ a5b54965. Nhánh d024f59f cung cấp delta V2 và kế toán lịch sử ZIP. Dữ liệu thử và log ở %LOCALAPPDATA%/RAMLabTools ngoài Git.

| Gate | Kết quả | Bằng chứng |
|---|---|---|
| A — Tích hợp | TESTED | Tương thích mở lại archive V1–V4, legacy fixture delta và kho CAS. Fixture delta, history và session được chạy lại trên WSL, đủ 21 ca gồm ca đọc và xuất qua đường archive hiện tại. |
| B — Vòng đời trang | DEVICE_VERIFIED | Fixture ARM64 tự đọc trang của mình trên K40, 3 giai đoạn với 8.192 → 16.384 → 4.096 B thu được. Byte thiếu 16.384 → 8.192 → 12.288 B từ các trang bảo vệ, cộng 8.192 B địa chỉ đã giải phóng ở giai đoạn cuối nằm ngoài inventory đó. Mỗi snapshot được khôi phục và đối chiếu từng byte. |
| C — Continuous và delta | PARTIAL | Job Dashboard cb6dd78822744e80a57a99a6559de1eb chạy 32 giây, 8 snapshot fixture đều xác minh, tổng 65.536 B payload và 264 B khối nén trong SQLite 102.400 B. Không tái sử dụng khối ở phiên fixture này vì payload đổi. App Lab qua Chromium ở baedc24708364e5682c80412c277aca2 tái sử dụng toàn bộ 262.144 B của snapshot thứ hai và khớp byte mẫu. Fixture dynamic độc lập giảm transcript ADB từ 57.415 B xuống 32.842 B (42,8%); thời gian 89/103 ms là một mẫu. Chưa nối protocol delta trên dây của fixture độc lập vào scheduler của Lab. |
| D — Quota và phục hồi | TESTED | Quota phiên, SQLite và lịch sử ZIP thực thi khi ghi. Lịch sử chạm giới hạn vẫn giữ archive phiên cũ. Startup chỉ dọn staging nội bộ đã quá hạn. Suite chạy crash mô phỏng, đầy đĩa và file hỏng. Ca rút USB vật lý Full Capture tiếp tục ngoài lượt nghiệm thu theo chỉ dẫn trước đó. Chưa cắt điện phần cứng. |
| E — Quyền, debug và profiling | DEVICE_VERIFIED | Chromium K40 giữ scope đã phê duyệt của app Lab, Debug Reader nhiều PID, Perfetto record/cancel, LLDB live và ELF/DWARF. ADB trở về UID 0 sau test và SELinux giữ Enforcing. Không còn ADB forward từ lượt thử. |
| F — Regression | TESTED | WSL 155/155. Windows 150 pass và 5 skip native/symlink. Node 194/194. LLDB validator 9/9. NDK ARM64 build và Root Child native WSL đối chiếu 8.192 B. |

Debug Reader K40 trong phiên 83d714272f8a46339a7251575caf2820 thu 25.165.824 B qua 6 snapshot, throughput 8,40 MB/s và latency p50/p95/p99 482/547/553 ms. Mapping kiểm kê 2.491 và 2.519 theo hai PID, snapshot bị giới hạn byte budget. Dung lượng archive là 34.577.084 B. Các số này thuộc Debug Reader, độc lập với phép đo giảm transfer fixture.

Log gồm dynamic-fixture-acceptance.log, dynamic-fixture-continuous.log, dynamic-integration-legacy.log và incremental-k40-integration.log. [Kiến trúc, API và bàn giao](RAM_LAB_INTEGRATION.md)
