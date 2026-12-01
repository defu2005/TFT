# TFT VOD Factory: kiểm toán và tiêu chuẩn tiếp tục

**Dừng mở rộng:** chỉ 7 job đã giao cho phiên ChatGPT nằm trong đợt audit; không mở nguồn/job/phiên mới. Hai job pilot cũ được giữ làm mốc thử, không được tính là deep-vision hoàn tất. Không xóa thêm input của job partial. Repo branch: `codex/tft-vod-factory`.

| VOD / job | Native frame đối chiếu | Timeline / bằng chứng | Kết luận |
|---|---:|---|---|
| Dokhy 0000 | 11.160/11.160 | 180 dòng, chỉ 4 mốc observed, 176 untested; 4 PNG | Partial, tiếp từ 30:03–30:18 |
| Kiyoon 0002 | 539/539 | 5 mốc, 14 dòng sự kiện chủ yếu Planner/tooltip, 47 PNG | Partial; Planner không phải live roster |
| Kiyoon 0003 | 600/600 | 4 mốc, 5 dòng sự kiện, 12 PNG và danh sách 12 frame đã xem | Partial; chưa xem hết cụm |
| Dokhy 0001 | 2.160/2.160 | 30 mốc, 9 dòng sự kiện, 38 PNG | Partial; lượt đầu 33:03–33:13 |
| Kiyoon 0005 | 2.160/2.160 | 30 mốc, 20 dòng sự kiện, 45 PNG; PTS cũ kiểm ở đơn vị µs | Partial; lượt đầu 11:10–11:20 |
| Dokhy 0002 | Chưa có hồ sơ chuẩn | Lỗi `StreamingExecNotEnabledContainerError` lúc audit | Khôi phục 5 giây đầu |
| Kiyoon 0004 | Chưa có hồ sơ chuẩn | Lỗi `StreamingExecNotEnabledContainerError` lúc audit | Khôi phục 5 giây đầu |

Đã kiểm ZIP gắn đúng job/attempt, SHA media và Skill (qua manifest/metadata), quét PTS theo frame, cận core và **146 SHA ảnh bằng chứng** (năm ZIP). Đây là xác minh dữ liệu đóng gói, không phải bằng chứng mô hình đã đọc mọi ảnh. Không thể quy đổi 146 PNG, 180 dòng placeholder hoặc điểm pixel thành số frame semantic. Không thể suy số cụm đã/chưa rà từ số dòng sự kiện; hồ sơ cũ thiếu danh mục cụm đầy đủ. `submitted` cũ nghĩa là vận chuyển kết quả, không phải đạt chất lượng. Không job nào trong đợt audit được gắn hoàn thành.

**Feedback:** 18 mục thô trong 5 ZIP hiện có, không phải 15 ở snapshot trước; gộp 8 nhóm, mỗi mục còn dấu vết về job và thứ tự. Xem `feedback-dedup.json`. Hai lỗi môi trường thực thi bổ sung được ghi ở bảng trên, không tính vào mục feedback nằm trong ZIP.

**Schema:** dùng một `analysis.jsonl` với 6 loại record (scan range, semantic frame, state, cluster, event, deep check). Từ ledger tính coverage theo từng trường/track, số frame quét và frame đọc theo ngữ nghĩa, cụm đã xét và cụm chưa xét. Validator kiểm ảnh, PTS, mẫu số, checkpoint, phạm vi core và trường hợp nguồn bị che; kiểm cơ học không thay chuyên gia xem ảnh. Giữ lại checkpoint cũ, chỉ làm lại ô/thời đoạn bị thiếu; không chỉnh receipt cũ, không bỏ qua lỗi untested.

**Skill:** thử bản riêng `0.2.0-rc1`; không sửa bản cài chính. Candidate thêm quét có checkpoint và PTS nguyên bản, schema/gate dùng chung, hướng dẫn owner/overlay/track và phân loại cue. Cần test lại quality trên dữ liệu nhiều cảnh hoặc footage có tooltip/augment rõ trước khi promote. File MP4/ảnh gốc và link riêng không lên GitHub.

## Hồi quy Kiyoon 40 giây

[Kiểm tra deep-vision độc lập](kiyoon40-deep.md): quét đủ 2.402 frame, đọc ngữ nghĩa 154 frame ít nhất một trường, 30 check, 108 PTS bằng chứng được đối chiếu. Trong mẫu combat: 13 cụm đề xuất, một đã xem nhưng chưa phân giải và 12 chưa xem. Không xác nhận cast có tên. Resume tại frame 600 khớp từng byte với một lượt chạy trực tiếp; checkpoint bị sửa bị từ chối. Bản chính không đổi.
