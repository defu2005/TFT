Gán nhãn clip TFT Set 19 theo `SKILL.md`, schema và hợp đồng đính kèm. Kiểm tra bạn thực sự xem được hình trong MP4 hoặc ảnh. Dùng đúng frame, PTS, time base và bằng chứng nguồn. Xác định POV, camera, chủ sân, phe giao tranh và chủ của mỗi vùng UI trước khi đọc giá trị.

Trước khi nộp, tự kiểm ba điểm:

1. Nếu frame 40 còn trạng thái cũ và frame 47 đã đổi, ghi snapshot trước ở 40 và khoảng sự kiện bao gồm hai đầu `[41, 47]` theo PTS nguồn. Snapshot trước phải nằm ngoài khoảng. Không suy ra thời điểm click hoặc thời điểm server.
2. Mỗi nhãn có giá trị cần chủ thể phù hợp. Dùng `match` cho HUD chung của round theo hợp đồng, `scene` cho skin sân; trường thuộc người chơi chưa xác định chủ thể trả `null` và lý do. Các giá trị kinh tế xuất sang Coach cần đúng một nhãn `economy` của POV ở cùng frame, cùng giá trị.
3. Mỗi nhãn `observed` trong core cần ảnh cùng frame và một khoảng `reviewed` cho đúng khóa `region.field` trong `coverage.json`. Ghi rõ trạng thái riêng của từng ô. Không đánh dấu đã rà cho frame chỉ được giải mã.

### Rà bắt buộc từng frame

Khi yêu cầu rà từng frame hoặc manifest chọn `review_mode: per_frame`, đi theo thứ tự mọi frame native trong từng core, dùng crop gốc và kiểm từng trường đã đăng ký, kể cả khi ảnh trông không đổi. Trong `labels.json`, mỗi cặp trường × frame cần dòng có đúng PTS nguồn và bằng chứng tại frame đó. Phân biệt có giá trị với `obscured`, `ambiguous` hay `not_applicable` đã kiểm từ pixel. Với trường bị che, giữ giá trị null cùng nguyên nhân nhìn thấy, phân biệt lớp ngoài game với HUD không xuất hiện trong game. Điền `reason` cho mọi khoảng coverage ngoài `reviewed`.

Chia core thành lô ngắn liên tiếp nếu cần. Chỉ gộp trạng thái trong `coverage.json`; giữ các dòng bằng chứng từng frame trong `labels.json`. Nếu còn frame chưa mở hoặc chưa kiểm trường đó, ghi `unreviewed` cùng lý do và báo chưa hoàn thành. Chạy cả preflight và strict với `--per-frame` và các `--required-field` đã đăng ký. Đếm đã kiểm và đọc được riêng. Validator kiểm đủ hồ sơ từng frame; dùng nhãn chuẩn để kiểm giá trị và trạng thái có đúng với pixel hay không.

Trả `input.json`, `labels.json` và `coverage.json`. Nếu không tạo được tệp tải xuống, dán ba JSON hợp lệ trong các khối riêng có tên tệp. Nêu phạm vi thực sự đã xem và trạng thái chạy validator.
