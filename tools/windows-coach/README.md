# TFT Coach cho Windows

**Live `NOT_RUN`.** Giao diện này chạy mô phỏng mặc định và có đường theo dõi chỉ đọc. Không có thao tác gửi input vào game.

Chọn **Mô phỏng thao tác người chơi** để mở [bàn thử synthetic](player-simulation.md) và điều khiển bằng nút hoặc kéo thả.

## Mở và chạy mô phỏng

1. Cài Python 3.10+ có Tcl/Tk và file association `.pyw`, Pillow, Git, Node.js và FFmpeg có FFV1/FFprobe bằng trình cài đặt hoặc gói phần mềm của máy. Nếu công cụ được giải nén ra thư mục riêng, chọn **Thư mục công cụ…** trong ứng dụng để thêm thư mục chứa các file thực thi.
2. Trong File Explorer, nhấp đúp **TFT Coach.pyw** ở gốc checkout. Để **Mô phỏng** và chọn **Chuẩn bị pipeline** một lần.
3. Chọn **Kiểm tra**, rồi **Bắt đầu**. Giao diện hiển thị thẻ BUY synthetic và kết quả dry-run `not_dispatched`. Chọn **Mở bằng chứng** để xem clip, JSONL, manifest và log. Chọn **Dừng** hoặc đóng cửa sổ để dọn cả cây tiến trình của ca. Ca bị dừng có manifest trạng thái; file clip có thể chưa encode xong.

Dữ liệu nằm trong `%LOCALAPPDATA%\TFTCoach`. Mỗi thư mục bên dưới `sessions` chứa `operator-manifest.json`. Mô phỏng lưu feed ở `checkpoint` và clip, verdict, JSONL ở `proof`. Giao diện dùng proof có sẵn của #70 và không đổi nguồn replay thành screen.

## Đường dẫn pipeline trong monorepo

Khi chạy trong monorepo `defu2005/TFT`, `Operation.components()` trong `operator_session.py` dùng trực tiếp đường dẫn cục bộ trong monorepo cho runner, producer và scorer mà không chạy `git fetch` để tải các SHA ghim từ xa.

Nếu cần dùng lại cơ chế tải SHA ghim từ xa, đặt `TFT_COACH_FORCE_REMOTE_PINS=1` trước khi mở ứng dụng. Khi chọn **Chuẩn bị pipeline**, ứng dụng tải các SHA ghim còn thiếu vào bộ nhớ đệm cục bộ.

## Theo dõi chỉ đọc sau khi đủ điều kiện

Cần thêm pywin32 và Tesseract, máy Windows được phép, client TFT đã mở trong phiên luyện tập và hồ sơ đúng layout đã duyệt. Chọn **Theo dõi Windows · chỉ đọc**, chọn cửa sổ theo HWND/PID, nhập bằng cách chọn file hồ sơ JSON và chọn ô BUY. Xác nhận patch, UI scale và phiên luyện tập. **Kiểm tra** và **Bắt đầu** đều xác minh geometry, DPI, công cụ, SHA checkout và nội dung profile HUD/Context bằng validator của producer ghim. Nếu giao diện báo lỗi profile, nhờ người phụ trách cung cấp hồ sơ đã duyệt đúng file HUD hoặc Context được nêu, chọn lại bằng **Chọn hồ sơ…**, xác nhận layout và chọn **Kiểm tra**. Khi nhấn **Bắt đầu** và các bước kiểm đã qua, đưa TFT ra foreground trong 5 giây và giữ cửa sổ ổn định.

Hồ sơ dùng cấu trúc `profileApproval` và `decision` của producer #79. Bổ sung `slotCentersPx` là danh sách năm cặp tọa độ vật lý đã hiệu chỉnh theo thứ tự ô shop. `profileApproval` cần `reference`, `layout`, `hud`, `context`. Layout có `patch`, `backend: "screen"`, `clientOriginPx`, `clientSizePx`, `dpiScalePercent`, `uiScalePercent`; mỗi profile có `path` và `sha256`. Decision dùng `purchaseMode: "visible_bench"`, một priority và `rollContext` rỗng. Đường dẫn profile được giải theo thư mục hồ sơ. Hồ sơ và tọa độ do người phụ trách hiệu chỉnh cung cấp. Giao diện không tự duyệt profile.

Ứng dụng nối #70 ở chế độ dry-run với #79 chỉ đọc; khi thành công, scorer #64 trả `not_dispatched`. File của phiên chỉ đọc nằm trong thư mục ca cục bộ và có thể chứa ảnh client. Manifest giữ SHA ghim và trạng thái; giữ các file này trong phạm vi được phép. Ca Windows trên client thật, profile đã duyệt và timing hiển thị chưa được xác minh trong lượt này.

## Pin và kiểm thử

- Runner #70 `744ed1d9c5319c2aae17abceb0d847205eb1a72c`, xếp trên #69 `996f2e2ba2d37df372bde180b06571c7e91afecd`
- Producer #79 `f70c4f61995e94f7b97f17e605ddc12696d522c2`
- Scorer #64 `add2b7e9f309be255c6e2ee3725e038f0c889aa4`

Test GUI cần display Tk. Test tích hợp đặt ba đường dẫn checkout `TFT_UI_TEST_RUNNER`, `TFT_UI_TEST_PRODUCER`, `TFT_UI_TEST_SCORER` trước khi chạy `python -B -m unittest discover -s tools/windows-coach -v`. Các biến này riêng cho test. CI Windows dùng cửa sổ giả và clip synthetic. Probe file association dùng shell verb Open trên image có sẵn Python windowed handler cho `.pyw`; bước này xác nhận cửa sổ Tk mặc định xuất hiện và đóng được. Khi thiếu handler, probe báo skip. Thao tác nhấp đúp Explorer trên máy người dùng vẫn cần xác minh riêng.
