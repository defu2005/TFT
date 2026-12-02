# Nhật ký quyết định kỹ thuật

## 2026-11-30 — RAM Snapshot Lab độc lập

- Giữ một dashboard, Capture Scheduler, OwnedJobs và Archive V2. Chuẩn hóa ràng buộc model thành tùy chọn. Gỡ ADB root/unroot tự động ở đường kiểm kê mapping cũ để mỗi chế độ chỉ dùng quyền đã được cấp. Giữ schema archive và định dạng telemetry cũ vì các consumer hiện có vẫn mở chúng. [Bộ chọn thiết bị](../tools/mobile-capture/ram-workbench/backend/owned_reader.py) · [Kiểm kê mapping](../tools/mobile-capture/ram-workbench/backend/process_maps.py)
- Ưu tiên helper được package manager cài trong APK debug và xác minh SHA-256 bằng bản build tin cậy. Đường chép tạm vẫn dùng được trên Android cho phép thực thi trong sandbox. K40 từ chối chạy helper chép tạm. APK debug có helper chạy qua run-as và không cần đổi SELinux, adbd hay quyền của ứng dụng sẵn có. [Reader](../tools/mobile-capture/ram-workbench/backend/debug_reader.py) · [Đối chiếu K40](RAM_LAB_REMAINING.md#native-debug-reader)
- Dùng Base64 cho trace qua ADB để bảo toàn protobuf. Capture thực cho thấy đường shell có thể đổi LF thành CRLF. Phương án ghi file trên điện thoại rồi pull làm phát sinh file cần dọn sau mất USB. Chọn trace tạm phía host, deadline remote, hủy subprocess cục bộ và poll bảng stats Trace Processor. [Perfetto](../tools/mobile-capture/ram-workbench/backend/perfetto_profile.py) · [Hành vi buffer upstream](https://perfetto.dev/docs/concepts/buffers)
- Chọn LLDB điều khiển attach với gdb-remote/Android Studio. Lab xuất từng stop, xác minh session trước khi detach và đưa báo cáo vào Inspector. Với LLDB 18, plugin Android gdb-remote và stop ID dương là bằng chứng kết nối khi SB Live/Core API không có. Kiểm chứng thật phân biệt core process plugin với remote và cho thấy SBProcessInfo không có dữ liệu trong phiên Android này. [Exporter](../tools/mobile-capture/ram-workbench/backend/lldb_session_export.py) · [Nghiệm thu](RAM_LAB_REMAINING.md#trạng-thái)
- Đọc Build ID, DIE và dòng DWARF trực tiếp từ ELF bằng pyelftools 0.33, với giới hạn quét và không theo debug link. Địa chỉ do người dùng truyền theo ELF sau khi trừ load bias. Dùng readelf và addr2line làm đối chứng, giữ LLDB offline cho metadata module. [ELF Inspector](../tools/mobile-capture/ram-workbench/backend/elf_details.py) · [Kết quả build và đối chiếu](RAM_LAB_REMAINING.md#native-build-và-elf)

## 2026-11-30 — Điều phối LLDB từ dashboard

- Mở rộng quy trình L02/L03 từ console sang dashboard hiện có. Dùng bộ chọn thiết bị/package/PID và Inspector chung. Chọn LLDB host Windows trong NDK r27d với Python nhúng, ADB forward loopback và socket abstract riêng từng phiên. Đã cân nhắc cầu relay sang WSL như lượt L02, nhưng toolchain Windows chạy trực tiếp và bỏ được hai tiến trình relay. [Bộ điều phối](../tools/mobile-capture/ram-workbench/backend/lldb_jobs.py) · [API SBProcess của LLDB](https://lldb.llvm.org/python_api/lldb.SBProcess.html)
- Attach dùng danh sách package debug đã cấu hình, SHA-256 của hai helper đóng gói và kiểm start ticks qua `run-as` trước/sau attach. Dashboard yêu cầu xác nhận cho từng PID và báo thời gian app tạm dừng. Chọn mở phiên mới sau khi quét lại USB để người dùng xác nhận danh tính tiến trình trên transport mới. [Exporter](../tools/mobile-capture/ram-workbench/backend/lldb_session_export.py) · [Nghiệm thu L04](RAM_LAB_REMAINING.md#lldb-dashboard-l04)
- Thử timeout cho thấy lldb-server có thể giữ PID ở tracing stop khi chỉ dùng HUP. Ưu tiên LLDB detach, sau đó dọn helper bằng danh tính executable, argv, PID đích và nonce, với watchdog cưỡng bức làm giới hạn cuối trên Android. Ghi trạng thái cleanup vào manifest và giữ stop report qua mất USB. [Bằng chứng timeout và cleanup](RAM_LAB_REMAINING.md#timeout)

## 2026-11-30 — Ngân sách Debug Reader và vòng đời Perfetto

- Chọn ngân sách opt-in 256 KiB–4 MiB/PID, giữ mặc định cũ, Archive V2 và giới hạn phiên 64 MiB. Không thay thứ tự vùng hoặc phạm vi quyền. Giao thức v2 báo thời điểm bắt đầu thử từng vùng để phân biệt lỗi hoặc gián đoạn giữa lần đọc với các vùng chưa đến lượt. Đã cân nhắc chụp toàn bộ vùng có cờ đọc, nhưng trên K40 số byte thuộc các vùng này vượt xa ngân sách tài nguyên hiện tại. [Reader](../tools/mobile-capture/ram-workbench/backend/debug_reader.c) · [Nghiệm thu ngân sách](RAM_LAB_REMAINING.md#ngân-sách-debug-reader)
- Đặt tên phiên Perfetto và dùng stop trigger riêng khi hết thời lượng hoặc hủy. Xác minh bằng bảng phiên của `perfetto --query`. Deadline của dịch vụ bảo vệ luồng khi host hoặc USB mất. Đã cân nhắc chạy Perfetto detached, nhưng luồng foreground dùng stdout giữ trace ngoài bộ lưu trữ của điện thoại. Giữ profile đã công bố riêng với staging và dọn staging cũ hơn năm phút khi Lab khởi động. [Recorder](../tools/mobile-capture/ram-workbench/backend/perfetto_profile.py) · [Tài liệu trigger](https://perfetto.dev/docs/reference/trace-config-proto#traceconfigtriggerconfig)
- Root child giữ PID con chưa reap đến cuối phiên và dùng `waitid(WNOWAIT)` để phân biệt child thoát với lỗi I/O khi bắt tay. K40 trả ADB UID 2000 và không có lệnh `su` khả dụng, nên chỉ nghiệm thu thay đổi native này trên WSL. [Root helper](../tools/mobile-capture/ram-workbench/backend/root_child_probe.c) · [Quan sát quyền](RAM_LAB_REMAINING.md#quyền-root-trên-k40)

## 2026-11-30 — Nghiệm thu quyền root và vòng đời child trên K40

- Cập nhật quyết định chỉ nghiệm thu root child trên WSL ở mục trước. Dùng quyền `adb root` được người vận hành xác nhận trên ROM userdebug, xác minh byte bằng helper đã ghim SHA-256 và trả ADB về quyền shell sau kiểm thử. Chọn giới hạn ACK phía helper bên cạnh deadline host để child bị treo không chặn các child khác. Giữ child đã thoát chưa reap đến khi đóng phiên để số PID không tái cấp trong phiên. Ghi kết quả đối chiếu prefix riêng và giữ nguyên trạng thái partial nếu thiếu byte. [Root helper](../tools/mobile-capture/ram-workbench/backend/root_child_probe.c) · [Evidence K40](RAM_LAB_REMAINING.md#r02-trên-k40)
- Dùng backend Debug Reader hiện có để kiểm hai app riêng UID, kể cả ca ghép sai package/PID. Đã cân nhắc mở tùy chọn tiến trình ngoài Lab trên backend root, nhưng hiện thiếu cơ chế cấp quyền theo từng đích. Giữ giới hạn child và trạng thái R03 BLOCKED. [Debug Reader](../tools/mobile-capture/ram-workbench/backend/debug_reader.py) · [Kết quả kiểm tra](RAM_LAB_REMAINING.md#r03-và-backend-debug-theo-quyền-package)

## 2026-11-30 — Ngân sách archive và khôi phục sau host crash

- Giữ trần 4 MiB/PID và tính trần phiên trên kích thước ZIP gồm metadata và integrity. Lượt 11 snapshot thật cho thấy chi phí archive đáng kể với bản đồ vùng lớn. Chọn từ chối archive vượt giới hạn, giữ snapshot đã công bố và chia rõ trạng thái vùng ở Inspector. [Archive V2](../tools/mobile-capture/ram-workbench/backend/owned_archive.py) · [Đo K40](RAM_LAB_REMAINING.md#p1--ngân-sách-4-mib-và-ảnh-hưởng-lên-đích)
- Ghi checkpoint Root Child sau khi archive qua SHA-256 và trước khi công bố trong API. Dùng manifest phiên để API có thể mở lại evidence sau crash. Ca Windows hiếm khi file đang mở được xử lý bằng retry hữu hạn. Với LLDB, ghi serial, nonce và hạn lease trước khi tạo forward. Khi mở lại danh sách, chỉ dọn forward đúng danh tính sau deadline và giữ stop report. Watchdog hiện có tiếp tục chịu trách nhiệm cho debugger trên điện thoại. [Job Manager](../tools/mobile-capture/ram-workbench/backend/owned_jobs.py) · [LLDB](../tools/mobile-capture/ram-workbench/backend/lldb_jobs.py) · [Ca host crash](RAM_LAB_REMAINING.md#p3--gián-đoạn-máy-chủ)

## 2026-12-01 — Root App Reader cho APK được cấp phép

- Thay quyết định giữ R03 ở quyền UID chẩn đoán bằng backend root đọc trực tiếp sau khi probe thành công trên K40. Ghim SHA-256 APK theo package và yêu cầu UID riêng, start ticks và quyền kernel. Dùng cùng mã native và format với Debug Reader, build binary root riêng để giữ điểm vào của Debug Reader. Dùng `process_vm_readv`; đã kiểm mở descriptor `/proc/PID/mem` để đánh giá quyền, nhưng không dùng đường đó cho capture. [Backend](../tools/mobile-capture/ram-workbench/backend/root_app_reader.py) · [Evidence](RAM_LAB_REMAINING.md#root-app-reader-r03)

## 2026-12-01 — Full Readable và Archive V3

- Giữ Quick Capture trên Archive V2 và thêm Full Capture trên Archive V3. Ưu tiên frame hex có offset và CRC32 qua ADB, spool đĩa có giới hạn và giải mã từng dòng. Binary framing cần kiểm transport riêng. Archive giữ ZIP_STORED cho payload và hash theo khối để giới hạn bộ nhớ host. [Archive](../tools/mobile-capture/ram-workbench/backend/owned_archive.py) · [Đo K40](RAM_LAB_REMAINING.md#full-readable-và-archive-v3)
- Ghim SHA-256 từng APK đã cài, gồm cả split, và giữ điều kiện UID riêng. Dùng kiểm tra inventory đầu/cuối để hạn chế gắn nhãn full khi mapping thay đổi. Giữ biên đọc 4 KiB trên K40 cho đến khi có phép đo gom nhiều page. [Native helper](../tools/mobile-capture/ram-workbench/backend/debug_reader.c) · [Ghim APK](../tools/mobile-capture/ram-workbench/backend/root_app_reader.py)

## 2026-12-01 — Danh mục và đăng ký Root App Reader

- Tách danh mục của Package Manager khỏi quyền capture. Giữ nguồn phê duyệt APK độc lập với thao tác đăng ký trong UI. Chọn registry ngoài repo, khóa theo hash của model/USB serial, Android user và package. Dùng atomic replace sau kiểm UID, split và SHA-256. Mỗi lần probe/capture tiếp tục dùng kiểm tra đã có của native reader. [Registry](../tools/mobile-capture/ram-workbench/backend/root_app_registry.py) · [Nghiệm thu](RAM_LAB_REMAINING.md#danh-mục-và-đăng-ký-root-app-reader)

## 2026-12-01 — Đăng ký kiểm thử từ danh mục APK

- Cập nhật quyết định đăng ký Root App Reader phía trên. Dashboard lấy kích thước và SHA-256 base/split trên thiết bị khi người vận hành chọn package. Registry lưu xác nhận và bộ hash theo thiết bị, Android user và package. Chọn giữ bộ phê duyệt backend riêng để quyền chạy probe và raw không phụ thuộc vào thao tác ghi xác nhận. Giữ tương thích với registry cũ. [Registry](../tools/mobile-capture/ram-workbench/backend/root_app_registry.py) · [K40](RAM_LAB_REMAINING.md#review-apk-và-đăng-ký-không-cần-pin-package)

## 2026-12-01 — Báo cáo lần thử đọc mapping của Root App Reader V3

- Ghi marker lần thử và trạng thái EFAULT riêng trong stream. Đếm mapping từ frame thực nhận để phân biệt mapping đã thử, mapping chưa tới vì giới hạn và mapping đã nhận prefix trước khi quyền bị từ chối. Chọn retry EINTR hữu hạn và giữ kiểm tra danh tính sau từng syscall. Debug Reader tiếp tục giới hạn theo cờ đọc. [Native helper](../tools/mobile-capture/ram-workbench/backend/debug_reader.c) · [Decoder](../tools/mobile-capture/ram-workbench/backend/debug_reader.py) · [Nghiệm thu K40](RAM_LAB_REMAINING.md#nghiệm-thu-attempt-all-memory-mappings)

## 2026-12-01 — Kiểm độ phủ V3 và thu hồi quyền trong phiên

- Kiểm tính nhất quán của địa chỉ mapping, payload liên tục, thống kê và khoảng thiếu khi mở Archive V3. Tính riêng số byte thuộc mapping chưa bắt đầu và độ phủ toàn inventory. Giữ format prefix hiện hành vì Hex và Diff dựa trên payload liên tục theo mapping. [Archive](../tools/mobile-capture/ram-workbench/backend/owned_archive.py)
- Dùng đường hủy job hiện có khi thu hồi quyền của đúng thiết bị và package. Serialize với tạo job để phiên kế tiếp phải qua kiểm registry mới. Cho phép route thu hồi hoạt động khi scheduler giữ khóa capture. [Job Manager](../tools/mobile-capture/ram-workbench/backend/owned_jobs.py) · [HTTP](../tools/mobile-capture/ram-workbench/backend/server.py)
- Truyền SHA-256 của inventory APK trong một đối số shell. Phương án cũ truyền cả đầu ra nhiều dòng của Package Manager. Vẫn kiểm toàn bộ đường dẫn và hash riêng từng base/split. [Root App Reader](../tools/mobile-capture/ram-workbench/backend/root_app_reader.py) · [Nghiệm thu](RAM_LAB_REMAINING.md#nghiệm-thu-cuối-root-app-reader-v3)

## 2026-12-01 — Phê duyệt máy chủ và đoạn rời trong archive

- Khôi phục phê duyệt APK trên máy chủ như điều kiện bắt buộc cho raw probe/capture. Giữ đăng ký metadata không cần cấu hình. Chọn kiểm bộ base/split và yêu cầu quyết định riêng trong registry để cấu hình hoặc thao tác UI đơn lẻ không mở quyền đọc. [Registry](../tools/mobile-capture/ram-workbench/backend/root_app_registry.py)
- Dùng Archive V4 cho fixture có nhiều đoạn rời vì V3 chỉ có payload prefix mỗi mapping. Giữ đường đọc V1–V3 và đối chiếu địa chỉ giao nhau trong Diff. Native V3 tiếp tục xuất format hiện tại và tôn trọng lỗi kernel. [Archive](../tools/mobile-capture/ram-workbench/backend/owned_archive.py) · [Diff](../tools/mobile-capture/ram-workbench/backend/owned_diff.py)

## 2026-12-01 — Đối chứng short read thực trên K40

- Dùng một mapping file-backed hai trang với file chỉ dài một trang. Yêu cầu syscall qua ranh giới EOF để chủ động thu một prefix, sau đó đối chiếu byte, vùng thiếu và EFAULT. Fixture chỉ đọc bộ nhớ do chính nó tạo, build riêng bằng target NDK và không nằm trong danh sách triển khai reader mặc định. [Fixture](../tools/mobile-capture/ram-workbench/backend/test_short_read.c) · [Nghiệm thu](RAM_LAB_REMAINING.md#chốt-root-app-reader-theo-phạm-vi-kiểm-thử)

## 2026-12-01 — Chốt nghiệm thu khi giữ cáp USB

- Bỏ ca rút cáp vật lý theo xác nhận của người vận hành. Giữ quy trình trong README cho lượt kiểm thử riêng nếu cần. Kết quả adbd restart chỉ áp dụng cho đổi transport và xác minh registry. [Báo cáo](RAM_LAB_REMAINING.md#chốt-root-app-reader-theo-phạm-vi-kiểm-thử)
- Bổ sung hồi quy cạnh tranh start/revoke. Chặn revoke tại thao tác lưu registry, thử start đồng thời rồi xác minh start bị từ chối sau khi thu hồi và khóa thiết bị được giải phóng. [Test](../tools/mobile-capture/ram-workbench/backend/test_root_app_reader.py)

## 2026-12-01 — Kho incremental sau bước capture

- Dùng SQLite transaction cho manifest và tham chiếu khối để thu hồi khi host crash. Mỗi snapshot tự đủ tham chiếu và checkpoint không cần replay chuỗi delta. Chọn khối cố định 1 MiB để seek Hex trực tiếp và giới hạn bộ nhớ. Đổi lại, việc xê dịch offset trong payload có thể giảm dedup. Tham khảo [Restic](https://restic.readthedocs.io/en/stable/100_references.html).
- Dùng Zstandard từ thư viện Python hoặc zstandard trên bản Python cũ. Tái dùng Inspector, Diff, ZIP export và giới hạn capture của Lab. Có thể dùng AES-256-GCM từ cryptography cho khối và manifest với tệp khóa riêng. [Zstandard](https://docs.python.org/3/library/compression.zstd.html) · [Storage](../tools/mobile-capture/ram-workbench/backend/snapshot_store.py)

## 2026-12-01 — Hợp nhất lịch sử fixture với kho snapshot của Lab

- Dùng đường ghi SQLite/Zstandard cho snapshot mới. Giữ fixture delta 4 KiB dưới dạng tương thích và đọc/xuất qua Inspector, Hex và Diff. Dùng bộ đếm lịch sử ZIP tách với quota thực của SQLite. Giữ dữ liệu đã công bố khi chạm hạn mức. [Archive](../tools/mobile-capture/ram-workbench/backend/owned_archive.py) · [Tích hợp](RAM_LAB_INTEGRATION.md)
- Kiểm transfer bằng fixture tự đọc các trang do nó quản lý. Chỉ phát tham chiếu sau khi kernel trả trang hợp lệ và so byte với lần trước. Xóa tham chiếu khi trang không đọc được. [Fixture](../tools/mobile-capture/ram-workbench/backend/test_dynamic_fixture.c)

## 2026-12-03 — Video màn hình trong Full Readable Capture

- Dùng scrcpy với video MKV riêng cho mỗi phiên Full Readable Capture và ghi hai mốc ISO 8601 từ log trình quay. Khởi động trước khi lập lịch đọc, yêu cầu scrcpy đóng video ở bước hoàn tất hoặc hủy. Lưu video và log ở cùng thư mục local với manifest. Chọn scrcpy vì đã được cấu hình trong Lab và hỗ trợ quay trực tiếp mà không cần lưu trung gian trên Android. [Recorder](../tools/mobile-capture/ram-workbench/backend/screen_recording.py) · [Vòng đời phiên](../tools/mobile-capture/ram-workbench/backend/owned_jobs.py)

- Cung cấp nút tải video từ dashboard sau khi phiên hoàn tất. Endpoint nội bộ đọc bản MKV đã xác nhận trong manifest và truyền theo khối để hỗ trợ video lớn. [API](../tools/mobile-capture/ram-workbench/backend/server.py)
