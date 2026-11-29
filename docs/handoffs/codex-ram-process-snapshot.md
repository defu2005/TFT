# Bàn giao: chụp toàn bộ RAM process vào một file

- Nhánh: `codex/ram-process-snapshot`.
- Ngày: 2026-11-29.
- Commit nền gần nhất: `d7cafeaf150b21b8e15a98b957eb3357072debe3` (snapshot riêng vùng).
- Phiên bản mã đã kiểm: Git tree `5b1ed76d8e84b571a50f84325c977eabe6338a0c` của `tools/mobile-capture/ram-workbench/`.
- Trạng thái: hoàn tất triển khai, kiểm thử offline và rà soát; chưa kiểm chứng đọc TFT trên K40.
- Phụ thuộc: tiếp nối Android RAM Snapshot Lab của `codex/ram`, commit `21e35b39d07d31fb14f6a6e29b4bd3bc79f48f3d`. Nhánh này chưa được merge vào `master` tại thời điểm làm việc; tiếp tục nhánh đã được người dùng giao và cho phép xuất bản.

## Mục tiêu

Người dùng cần thu toàn bộ vùng RAM liên quan đến process TFT đang chọn, lưu vào một file để phân tích sau. Chế độ mới tự duyệt mọi mapping có cờ đọc tại lúc bắt đầu; các vùng ẩn danh và thư viện đều thuộc phạm vi, không phụ thuộc bộ lọc bảng hoặc tên đường dẫn có chữ TFT. Chế độ chụp riêng một vùng vẫn được giữ.

## Đã xong

- `full_process_snapshot.py` điều phối helper C hiện có theo chunk tối đa 16 MiB, không áp giới hạn 64 MiB cho tổng snapshot. Deploy helper và mở context root/device một lần; giữ đúng serial và định danh phiên process.
- Một file `snapshot.tftsnap` dạng ZIP64 không nén chứa `memory.bin`, `manifest.json`, `maps-before.txt`, `maps-after.txt`. Không cần giữ JSON rời để phân tích.
- Payload chỉ gồm các byte đã đọc và xác minh khi truyền. Không chèn số 0 vào khoảng thiếu. Segment giữ địa chỉ gốc, độ dài cần đọc/thực đọc, offset trong payload và lỗi; manifest giữ mọi mapping, kể cả vùng excluded.
- Copy theo block 1 MiB; tối đa một chunk tạm trên điện thoại và một chunk tạm trên laptop. Kiểm tra dung lượng dự kiến trước khi đọc và trong khi chạy. Metadata có ngân sách riêng 32 MiB.
- Kiểm tra process/mapping trước và sau các phần đọc. Chunk không xác minh được hoặc truyền sai bị loại thành khoảng thiếu. Lỗi toàn cục như EPERM dừng sớm và ghi cả phần chưa thử.
- Cancel hoặc lỗi USB vẫn đóng gói dữ liệu trước đó nếu archive còn an toàn. Lỗi khôi phục quyền ADB được ghi bằng `access_restored: false`. Lỗi ghi ZIP nghiêm trọng không xuất bản file có thể hỏng.
- Job nền hỗ trợ tiến độ, dừng, khôi phục sau khi tải lại trang; mọi thao tác ADB khác dùng chung khóa. Terminal state chỉ công bố sau khi trả khóa. Shutdown chặn job mới và yêu cầu các worker dọn hợp tác.
- Job kết thúc chỉ giữ tham chiếu tới report trên đĩa. Lịch sử compact từng report để không giữ 30 bộ metadata lớn cùng lúc. Download theo luồng.
- Khi archive đã hoàn tất nhưng ghi report hoặc rename thư mục thất bại, giữ archive tại staging và trả đường dẫn phục hồi. Không xóa file hoàn chỉnh chỉ vì Lịch sử chưa cập nhật.
- Giao diện có nút toàn process nổi bật, dung lượng dự kiến, tiến độ/cancel, một nút tải `.tftsnap`, các bảng phân trang 100 hàng và các lỗi giải thích được.
- `snapshot_inspect.py` mở file offline: `summary --verify`, tìm UTF-8/hex và đọc theo địa chỉ gốc. Đọc/tìm bằng bộ đệm giới hạn, không ghép qua khoảng thiếu, không extract archive ra filesystem.

## Kết quả kiểm chứng

Các phép kiểm dùng đúng tree nêu ở đầu tài liệu, dữ liệu tổng hợp và thiết bị/ADB giả lập. Không chạy ADB thật hoặc dùng dữ liệu RAM game thật.

| Phép kiểm | Dữ liệu/môi trường | Kết quả |
| --- | --- | --- |
| `python3 -B -m unittest discover -s tools/mobile-capture/ram-workbench/backend -p 'test_*.py'` | Linux, Python; fixtures, syscall/ADB giả lập và phép thử kernel từ chối thật | 98 test: 96 đạt, 2 bỏ qua có điều kiện |
| Phân bố bộ backend | Maps 11, reader riêng vùng 25, full snapshot 19, inspector 25, HTTP 18 | Hai skip nằm trong reader riêng vùng, giữ nguyên lý do cũ |
| Native C trong bộ test | `cc -std=c11 -O2 -Wall -Wextra -Werror` | Biên dịch và các ca thực thi được phép đạt |
| Phạm vi lớn hơn 64 MiB | Một mapping tổng hợp 70 MiB + 7 byte; helper giả trả short reads | Lập kế hoạch 5 chunk không quá 16 MiB, không cắt tổng; đây không phải benchmark dump RAM thật |
| Writer → archive → inspector | Writer thực, simulated device, 24 byte và một mapping excluded | SHA/CRC đúng; không tạo hit giả qua khoảng địa chỉ trống |
| JSDOM + HTTP/server/writer thật | Thiết bị/helper giả lập; script tại `/tmp/tft-full-dom/http_smoke.cjs` | 11 luồng đạt; 0 lỗi script, 0 API lỗi ngoài dự kiến |
| Frontend JSDOM với fetch giả | Job/cancel, mất poll/response POST, khôi phục, phân trang và hồi quy selected-region | 12 nhóm hành vi đạt; thêm phép thử reload rồi refresh trễ xác nhận report vẫn hiển thị |
| `node --check` cho hai file JS và `git diff --check` | Phân tích cú pháp và whitespace | Đạt |

11 luồng HTTP đi qua bootstrap, bộ lọc bảng không làm hẹp scope, async start/root/identity, reload đang chạy, download archive mở được offline, holes, EPERM, cancel giữ byte, mất poll rồi khôi phục, history và địa chỉ selected-region vượt `2^53`.

Hai test native positive bị bỏ qua vì phép dò độc lập `process_vm_readv` đọc chính buffer của process cũng trả EPERM trên host. Không coi đường success/partial giả lập là bằng chứng đọc TFT thành công. Chromium không chạy được: launcher `/usr/bin/chromium` có nhưng binary đích thiếu; kiểm tra giao diện là DOM + HTTP, chưa kiểm tra bố cục bằng trình duyệt thật.

## Quyết định và giới hạn

- Scope là các mapping readable của một process tại đầu lượt, không phải toàn bộ RAM vật lý hoặc tự gom các process phụ khác.
- `complete` đòi đủ byte đã lên kế hoạch và các đối chiếu thành công. `partial`, `failed`, `cancelled` vẫn có thể chứa những byte trước đó đã xác minh; phải đọc cả cờ identity/mapping/transfer và lỗi.
- `verified_file` mô tả các lần truyền chunk; `memory_sha256` mô tả payload thực đã đóng gói. Chunk hỏng có thể bị loại, nên payload còn lại vẫn xác minh được dù transfer flag là false.
- Không dừng process; `non_atomic: true`. Không giả định mọi byte cùng một thời điểm. Không thay quyền của mapping hay chính sách SELinux.
- Reader ARM64 hiện có được tái sử dụng, chưa thay ABI/CLI helper. Binary và dữ liệu runtime không vào git.
- Archive version 1 độc lập với report version 1 của snapshot riêng vùng. Inspector kiểm phiên bản, địa chỉ, offset, độ dài, tính liên tục và các giới hạn metadata trước khi dùng.
- Inspector không biết schema vàng/máu/shop của TFT. Nó cung cấp byte, địa chỉ và kiểm chứng để hỗ trợ bước phân tích sau.

## Tiếp tục trên thiết bị

1. Đọc README, cung cấp binary `process-snapshot-arm64` theo hướng dẫn đã có, rồi khởi động lại server bằng `python -B tools/mobile-capture/ram-workbench/backend/server.py`.
2. Chọn process TFT, tải maps, xem tổng dung lượng và quyền, bấm **Chụp toàn bộ RAM process**.
3. Kiểm tra UID/root được khôi phục sau thành công hoặc dừng, và số byte thực tế/thiếu trong báo cáo. Chỉ kết luận đọc TFT thành công sau phép đo này.
4. Tải `.tftsnap`, chạy `snapshot_inspect.py <file> summary --verify`; dùng `find` và `read` để phân tích offline theo địa chỉ.
5. Nếu publication báo đường dẫn recovery, sao chép file `.tftsnap` đã giữ ở đó; không xóa staging trước khi lấy file.

## Công việc và dữ liệu còn chờ

Không có worker hoặc ADB thật đang chạy từ phiên triển khai. Không có request liên workstream mới. Phép kiểm chứng thiết bị cần máy của người dùng có TFT/K40 và quyền ADB phù hợp; chưa có kết quả đọc toàn process TFT thật để báo cáo.
