# RAM Snapshot Lab — trạng thái nghiệm thu

Cập nhật 2026-11-30 trên nhánh `codex/lab-lldb-session`, từ base `970837ea92e49bc1b4a06af77227fe8bf8e3abee`. Source nghiệm thu `4fa298ce8dacdae5c8d43536da68a79746756fb2`. Lab chạy trên Windows, build và chạy regression native trên WSL Ubuntu 24.04. Thiết bị nghiệm thu là Redmi K40 Gaming (`ares`), Android API 34, ARM64, ADB shell UID 2000 và SELinux Enforcing.

## Trạng thái

| ID | Trạng thái | Evidence hoặc tiêu chí chưa đạt |
|---|---|---|
| R01 — Ngữ cảnh shell, debug, root | DEVICE_VERIFIED | ADB shell UID 2000. `run-as` xác nhận UID app thử nghiệm, PID và quyền đọc byte. Không có xác nhận UID 0 trên K40. Đường metadata chỉ dùng ADB UID hiện tại. |
| R02 — Root child reader | TESTED | Hai tiến trình con trên WSL cho đúng 4.096 byte mỗi buffer. ARM64 build thành công. K40 chưa có môi trường root được cấp để cài helper và chạy giao thức. Liên quan `backend/root_children.py` và `backend/root_child_probe.c`. |
| R03 — Root reader ứng dụng tổng quát | BLOCKED | Chưa có đường thực thi UID 0 và ứng dụng ngoài được cấp quyền cho cơ chế này. Cần reader có xác minh danh tính và quyền từ nền tảng, cùng đối chiếu byte trên thiết bị. |
| D01 — Debug reader | DEVICE_VERIFIED | APK debug của Lab có hai tiến trình thật. Single, continuous, partial do giới hạn byte, timeout, process restart và reset transport USB chạy trên K40. Snapshot và byte đối chiếu bên dưới. Trường hợp kernel tái dùng đúng số PID được kiểm qua start ticks ở regression. Chưa tái tạo cùng số PID trên K40. |
| L01 — LLDB offline | TESTED | LLDB 18.1.3 thật đọc ARM64, architecture và UUID đối chiếu GNU Build ID. |
| L02 — LLDB live evidence | DEVICE_VERIFIED | LLDB 18.1.3 trên WSL và NDK lldb-server 18.0.4 trên K40. Phiên PID 14612 xuất stop ID 1, 32 thread, 4 module và symbol frame đầu. Đối chiếu console LLDB rồi detach. Chromium mở được JSON. |
| L03 — Detach từ console Lab | DEVICE_VERIFIED | PID 15586, 29 thread, 4 module. `lab-detach-live` kiểm PID/session/stop ID, detach thành công, app vẫn chạy và ADB forward đã được dọn. |
| L04 — Điều phối debugger từ dashboard | DEVICE_VERIFIED | Hai phiên đồng thời trên K40. Đã kiểm attach/detach riêng từng PID, timeout, giữ evidence sau reset USB và attach mới trên transport mới. Chi tiết ở [nghiệm thu L04](#lldb-dashboard-l04). |
| P01 — Perfetto profile | DEVICE_VERIFIED | Perfetto Android v42.0, Trace Processor v59.1. Hai PID/UPID, counter RSS và swap, biểu đồ và tải report đã chạy qua Chromium. |
| P02 — Perfetto cancellation và cleanup | DEVICE_VERIFIED | Hủy giữa capture kết thúc worker cục bộ và không để lại trace tạm trong phiên. Host có cleanup staging quá một giờ, có regression. Chưa có xác nhận remote dừng trước deadline khi host/USB mất kết nối. |
| E01 — ELF/DWARF | TESTED | pyelftools 0.33 trên Windows/WSL. Đối chiếu ARM64 với readelf và addr2line, kiểm file stripped, core thật và ELF bị cắt ngắn. Symbolization có giới hạn quét và chỉ dùng debug info nhúng. |
| B01 — CMake NDK | TESTED | Cả ba executable ELF64 AArch64 PIE, API 24. Debug reader và permission probe đã chạy trên K40. Root child chỉ nghiệm thu chạy trên WSL vì K40 chưa cấp UID 0. |
| Q01 — Regression | DEVICE_VERIFIED | Windows Python 87 đạt, 3 skip dành cho native Linux. WSL Python 90/90 gồm native fixture. Node 194/194, validator LLDB 9/9. Chromium end-to-end có thiết bị thật. |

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
