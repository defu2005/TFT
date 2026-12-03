Gán nhãn clip TFT Set 19 theo `SKILL.md`, schema và hợp đồng đính kèm. Kiểm tra bạn thực sự xem được hình trong MP4 hoặc ảnh. Dùng đúng frame, PTS, time base và bằng chứng nguồn. Xác định POV, camera, chủ sân, phe giao tranh và chủ của mỗi vùng UI trước khi đọc giá trị.

Trước khi nộp, tự kiểm ba điểm:

1. Nếu frame 40 còn trạng thái cũ và frame 47 đã đổi, ghi snapshot trước ở 40 và khoảng sự kiện bao gồm hai đầu `[41, 47]` theo PTS nguồn. Snapshot trước phải nằm ngoài khoảng. Không suy ra thời điểm click hoặc thời điểm server.
2. Mỗi nhãn có giá trị cần chủ thể phù hợp. Dùng `match` cho HUD chung của round theo hợp đồng, `scene` cho skin sân; trường thuộc người chơi chưa xác định chủ thể trả `null` và lý do. Các giá trị kinh tế xuất sang Coach cần đúng một nhãn `economy` của POV ở cùng frame, cùng giá trị.
3. Mỗi nhãn `observed` trong core cần ảnh cùng frame và một khoảng `reviewed` cho đúng khóa `region.field` trong `coverage.json`. Ghi rõ trạng thái riêng của từng ô. Không đánh dấu đã rà cho frame chỉ được giải mã.

Trả `input.json`, `labels.json` và `coverage.json`. Nếu không tạo được tệp tải xuống, dán ba JSON hợp lệ trong các khối riêng có tên tệp. Nêu phạm vi thực sự đã xem và trạng thái chạy validator.
