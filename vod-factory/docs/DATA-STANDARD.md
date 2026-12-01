# Chuẩn dữ liệu TFT VOD Factory

Tài liệu chung cho worker và coordinator phân tích **hậu trận**. [Runbook RC1](RC1-RUNBOOK.md) hướng dẫn bàn giao và kiểm định. Định nghĩa chính xác của định dạng nằm ở [hợp đồng Vision v1](../skills/candidates/0.2.0-rc1/references/worker-v1.md), [JSON Schema](../skills/candidates/0.2.0-rc1/references/vision-v1.schema.json) và [validator](../skills/candidates/0.2.0-rc1/scripts/audit_bundle.py). Các ví dụ dưới đây không phải dữ liệu huấn luyện.

## Định danh, thời gian, bằng chứng

- Mỗi job thuộc một nguồn VOD; mỗi attempt có bộ kết quả bất biến, gắn `job_id`, `attempt_id`, `worker_id`, hash MP4 và hash Skill. Không dùng tên tướng làm ID cá thể.
- `frame` là chỉ số cục bộ **0-based** trong clip gốc. Tính `vod_ns` từ manifest: `source_origin_ns + round(source_pts_ticks[frame] * n * 1_000_000_000 / d)`, dùng số hữu tỉ và ties-to-even; `[n,d]` là `source_time_base`. Không lấy frame/FPS làm PTS. Đo timestamp lúc sự việc bắt đầu **hiện trên hình**, không suy ra thời điểm input. Nếu mốc neo VOD tuyệt đối chưa chắc, ghi rõ.
- Timeline, event và semantic review chính thức thuộc core nửa mở `[core_start_ns, core_end_ns)`. Context có thể dùng làm bằng chứng nhưng không tính trùng vào số sự kiện hay độ phủ core. Quy trình cắt mặc định: 180 giây core, thêm tối đa 3 giây ở mỗi đầu, giữ FPS và độ phân giải gốc; đọc các biên thực tế từ manifest.
- Mỗi chứng cứ có `id,frame,vod_ns,asset,asset_sha256`; crop có `crop_xywh`. `semantic_frame` cần PNG full-frame đúng frame, crop lossless chỉ bổ sung. Chỉ đưa tài liệu và metadata không nhạy cảm lên GitHub; không push media/crop, đường dẫn riêng, token hay ZIP bằng chứng vào repo công khai.

## Các tệp và loại dòng

Nộp `analysis.jsonl` (một đối tượng JSON UTF-8 mỗi dòng), `evidence.json`, ảnh PNG, `report.json` và `feedback.json` theo từng attempt. `schema_version` trong report là `tft.factory.vision.v1`. Ledger có sáu loại dòng:

| Loại | Điều cần giữ |
|---|---|
| `scan_range` | Khoảng frame đã quét, nửa mở; ghi PTS frame đầu và cuối thật. |
| `semantic_frame` | Chỉ đếm frame và các field thực sự xem; kèm PNG gốc. |
| `state` | Anchor là frame đầu thuộc core trong mỗi giây VOD có frame; ghi đủ field, không bỏ những field chưa đọc. |
| `cluster` | Cụm đề xuất, domain, khoảng frame, frame đã xem và chứng cứ. Phân biệt `confirmed`, `rejected`, `unresolved`, `unreviewed`. |
| `event` | Liên kết cluster và bằng chứng đúng onset. Tách mở tooltip, mua/bán, reroll, đổi vị trí, hiệu ứng combat và sát thương quy thuộc. |
| `deep_check` | Ghi từng lượt kiểm sâu cho board, bench, tên tướng, sao, đồ, hex, scouting và combat. Nêu cách đã kiểm và điểm còn thiếu. |

Mỗi trường hoặc track khai báo một trạng thái: `observed` (thấy trực tiếp), `inferred` (có căn cứ nhưng phải suy luận), `obscured` (bị che), `ambiguous` (có tín hiệu nhưng chưa phân giải), `not_applicable` (đã xem và không áp dụng), `untested` (chưa xem). Không ghi `[]` hay `0` thay cho `null`. Trạng thái không xác định cần lý do; `obscured` và `ambiguous` còn cần chứng cứ và các cách đã thử theo hợp đồng.

## Bằng chứng đủ cho từng trường

- **Board/bench:** gắn chủ sân và track cá thể; tách tướng, linh thú, quái, clone và Planner. Nếu camera đổi hoặc có che khuất, không tự nối track. Dữ liệu scout thuộc chủ sân đang được xem.
- **Tên tướng:** ưu tiên bảng chi tiết của quân được chọn, hoặc giao dịch shop có tên, vàng và mẫu mới xuất hiện rồi được theo dõi. Mẫu đối chiếu có thể hỗ trợ tên *loại* tướng ở clip liền kề khi có thêm dấu hiệu hình thể; không tự nối cùng cá thể, sao, đồ giữa các quân giống nhau.
- **Sao/trang bị:** dùng dấu hiệu hiển thị rõ trên đúng tướng, đối chiếu bảng chi tiết hoặc chuỗi nâng sao/gắn đồ khi có. Không dùng riêng kích thước, màu hay ánh sáng khi mua làm chuẩn. `items:[]` chỉ khi thấy rõ toàn bộ ô trang bị trống trên đúng quân tại thời điểm đó.
- **Hex:** xác minh hướng và hiệu chuẩn lưới (ví dụ khi kéo tướng); phân biệt vị trí chân với tâm thân/thanh máu. Nếu chiếu lưới sang frame khác, kiểm mốc nền độc lập và chỉ gán ô khi vùng sai số không giao ô kế cận. Cấu trúc xuất dùng `row,col,calibration_id` theo hợp đồng; ghi rõ quy ước nếu ảnh minh họa dùng hàng/cột 1-based.
- **Combat:** tách chớp, hướng đạn, va chạm và số nổi khỏi kết luận caster → target. Chỉ gán quan hệ khi có chuỗi trước–trong–sau và không còn nguồn/đích cạnh tranh hợp lý. Không biến số chồng nhau thành một lượng sát thương.
- **Tham chiếu liên clip:** giữ hash nguồn, PTS, crop, chủ sân, loại tướng và ID cá thể riêng. Khi có đoạn chồng lấn, đối chiếu pixel và trạng thái camera trước khi nối. Hai frame khớp không chứng minh toàn đoạn liên tục. Không tái dùng mẫu qua Set/patch chưa xác minh.

## Báo cáo chất lượng

Tách **frame quét** khỏi **frame xem ngữ nghĩa**; công bố cả hai cho clip/core. Báo độ phủ từng field và từng track, số cụm đã xem (xác nhận/loại/chưa phân giải) và chưa xem. Kèm thời gian thực đo; thiếu số đo để `null`. Không dùng scan, anchor được tạo hay ZIP hợp lệ thay cho độ chính xác.

Khi có tập kiểm độc lập, báo riêng tỷ lệ đúng trên nhãn đã trả, độ phủ trên những trường có thể xác minh và tỷ lệ trường có thể xác minh trong mẫu. Không có tập kiểm thì ghi `not_measured`; không suy độ chính xác từ số cụm. Kết quả `partial` giữ checkpoint để tiếp tục, không vào dataset huấn luyện.
