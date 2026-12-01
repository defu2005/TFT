# RAM Snapshot Lab — tích hợp capture và lưu trữ

## Architecture và nhánh nguồn

Dashboard hiện tại và HTTP loopback dùng chung bộ chọn USB, package và PID. Job Manager lập lịch và giữ thiết bị. Native reader phát frame, decoder xác minh byte và inventory. Mỗi snapshot lưu payload đã nhận và metadata vùng. Inspector, Hex và Diff đọc qua cùng một giao diện archive. Perfetto và LLDB dùng các job, báo cáo và kiểm tra quyền riêng có sẵn trong Lab.

| Nhánh đã đối chiếu | Quyết định |
|---|---|
| codex/ram, codex/ram-region-errors | Giữ đường reader, tiến độ, và hành vi tiếp tục khi lỗi nằm trong một vùng. |
| codex/ram-storage-budget (d024f59f) | Dùng lại bộ đếm lịch sử ZIP và bộ đọc delta cũ. Chuyển capture mới qua kho SQLite/Zstandard đã có trên nhánh Lab. |
| codex/ram-root-child-acceptance, codex/ram-debug-reader, codex/ram-app-profiler | Giữ đường kiểm thử tiến trình con, debug đã cấp quyền và profiling. |
| codex/ram-process-snapshot, codex/ram-snapshot-import | Giữ kiểm tra và đọc archive qua định dạng V1–V4. Không cherry-pick reader quét toàn tiến trình của nhánh lịch sử. |

## Build, cài đặt và Dashboard

Lệnh build NDK r27d, cấu hình Python/Zstandard, triển khai và đối chiếu phiên bản helper nằm trong README. Chọn thiết bị, reader và package được cấu hình. Kiểm tra UID/PID, thời điểm khởi động, kết quả probe và trạng thái SELinux trước khi capture. Full Snapshot tạo ZIP độc lập. Incremental Snapshot yêu cầu khởi động Lab với --snapshot-store. LLDB và Perfetto dùng lựa chọn cùng giao diện và phụ thuộc cấu hình công cụ upstream. [README](../tools/mobile-capture/ram-workbench/README.md)

Target CMake dynamic-fixture-test-arm64 là fixture test do Lab sở hữu, build riêng và không thuộc bộ reader triển khai. Chạy fixture mặc định để lấy full transcript, hoặc dùng --delta để so sánh transfer. Decoder fixture trong test_dynamic_fixture.py xác minh từng trang, hủy tham chiếu khi vùng mất hay không đọc được và đối chiếu archive khôi phục. Trong WSL có thể biên dịch file C bằng cc và đặt RAMLAB_DYNAMIC_FIXTURE trỏ tới executable trước khi chạy suite.

## HTTP API Reference

Server bind 127.0.0.1. Các POST ghi trạng thái yêu cầu JSON và Origin khớp địa chỉ Lab. ID phiên và snapshot là chuỗi hex 32 ký tự.

| Method và route | Hành vi |
|---|---|
| GET /api/owned/devices | Thiết bị và reader khả dụng |
| GET /api/owned/storage | Trạng thái kho, lịch sử incremental và quota ZIP |
| POST /api/owned | Tạo job với mode, giới hạn thời gian và target. Capture nhận storage_mode full hoặc incremental. |
| GET /api/owned/{session} | Tiến độ, trạng thái và snapshot đã công bố |
| POST /api/owned/{session}/cancel | Yêu cầu hủy job đang chạy |
| GET /api/owned/{session}/session | Báo cáo đã chốt |
| GET /api/owned/{session}/snapshots/{snapshot} | Manifest, vùng, khoảng thiếu và integrity. Query address/offset phân trang Hex. |
| GET /api/owned/{session}/snapshots/{snapshot}/download | ZIP độc lập hoặc ZIP dựng từ checkpoint |
| GET /api/owned/{session}/diff/{left}/{right} | Đối chiếu phạm vi giao nhau và trạng thái mapping |
| POST /api/owned/root-app-details, root-app-register, root-app-verify | Metadata và registry Android user 0 |
| POST /api/owned/root-app-raw-authorize, root-app-raw-revoke, root-app-targets | Quản lý quyền thử và probe theo danh tính PID |
| GET/POST /api/owned/lldb | Tình trạng và tạo job LLDB theo cấu hình |

## Snapshot Format Specification

V1 là import lịch sử. V2 chứa manifest.json, maps.txt, regions.json, missing_ranges.json, capture_stats.json, integrity.json và memory.bin. V3 stream payload của Root App Reader. V4 mô tả từng đoạn thực nhận với offset ảo, offset trong payload và độ dài. Khoảng thiếu được lưu trong metadata, không được đệm vào payload. Legacy fixture delta có thay đổi các block 4 KiB và cần archive baseline đúng SHA-256. Mất hoặc sai baseline làm restore thất bại.

## Incremental Storage Specification

Kho SQLite chứa các khối 1 MiB được định danh bằng SHA-256, nén với Zstandard và tùy chọn AES-256-GCM. Mỗi snapshot commit manifest và toàn bộ tham chiếu có thứ tự trong một transaction. Có thể dựng lại bất kỳ snapshot đã commit mà không cần replay chuỗi. Inspector và Diff đối chiếu byte theo địa chỉ và giữ khoảng trống. Snapshot mới giữ inventory riêng kể cả khi lớn hơn baseline. Bộ đọc delta lịch sử được dùng cho tương thích. Capture mới dùng một đường ghi incremental.

## Storage and Recovery

--archive-history-limit-mib giới hạn ZIP và legacy delta đã công bố trong các phiên. --snapshot-store-limit-mib giới hạn file database bằng quota SQLite. Các giới hạn phiên và reserve đĩa vẫn áp dụng. Nếu chạm quota, Lab từ chối ghi tiếp và giữ các snapshot đã công bố. Không xóa dữ liệu tự động. Dùng CLI kho để xem trước retention, áp dụng khi người vận hành phê duyệt và compact offline nếu cần. Khởi động lại với cùng output, cấu hình kho và khóa. Kiểm integrity trước khi xuất dữ liệu. Để phục hồi USB, quét lại và lấy transport/PID/start ticks mới.

## Authorization Model

Root App Reader yêu cầu digest package/split được phê duyệt trong cấu hình máy chủ, xác nhận trong registry và quyền truy cập kernel tại thời điểm đọc. Probe và danh tính thực thi là bằng chứng riêng. Root UID và checkbox không cấp thêm quyền kernel. Debug Reader và LLDB giới hạn theo ứng dụng debug đã cấp quyền. Fixture vòng đời vùng nhớ chỉ đọc trang của chính tiến trình thử.

## Test Report và giới hạn

Bằng chứng tổng hợp và trên Redmi K40 được liệt kê trong báo cáo nghiệm thu. Tỷ lệ giảm byte ADB của fixture độc lập chỉ tính dữ liệu stdout qua ADB, chưa đo USB bus overhead. Đường capture Dashboard hiện tại vẫn gửi payload full rồi dedup trên host. VMA được giải phóng và tái tạo cùng địa chỉ, backing và thuộc tính giữa hai lần lấy mẫu có thể không phân biệt được. Các thay đổi quan sát được, lỗi kernel và byte thiếu được giữ riêng. Thử crash ở cấp tiến trình khác với cắt điện phần cứng. Ca rút cáp trong Full Capture đã được người vận hành loại khỏi lượt nghiệm thu trước và chưa chạy lại. [Báo cáo](RAM_LAB_REMAINING.md#tích-hợp-dynamic-ram-snapshot-lab)

## Handoff

Nhánh tích hợp lấy codex/lab-lldb-session làm nền để review phần thay đổi. Dùng commit theo nhóm tương thích kho, fixture và tài liệu. Evidence, APK, khóa và raw snapshot nằm trong thư mục riêng ngoài Git. Gate còn lại là tích hợp delta trên dây ADB của fixture vào Job Manager, và thử mất điện ở mức phần cứng nếu có môi trường phù hợp.
