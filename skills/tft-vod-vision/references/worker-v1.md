# Hợp đồng TFT VOD Factory Vision v1

Mỗi job/attempt nộp **một** `analysis.jsonl`, `evidence.json` (mảng metadata chứng cứ), PNG lossless, `report.json`, và `feedback.json` (danh sách vấn đề/đề nghị, có ID chứng cứ nếu có). Không ghi đè gói/receipt cũ. File JSONL được gọi là schema `tft.factory.vision.v1`, không có nghĩa đã được chứng nhận đúng ngữ nghĩa; coordinator vẫn đối chiếu ảnh/crop.

### Quy tắc chung
- Mọi ID dòng là duy nhất trong attempt. Frame là 0-based trong clip, không phải số giây. `vod_ns = source_origin_ns + round(source_pts_ticks[frame] × source_time_base[0] × 10^9 / source_time_base[1])` (round ties-to-even, không dùng số thực nhị phân). Timeline/events chỉ thuộc `[core_start_ns, core_end_ns)`; context chỉ làm chứng cứ. Ghi sự kiện tại lần đầu *thấy trên hình*, không đoán thời gian input.
- Evidence có `id,frame,vod_ns,asset,asset_sha256` kèm PNG thật; crop khai báo `crop_xywh`. Không gắn một PNG crop cho toàn frame.
- Status từng trường/track: `observed`, `inferred`, `obscured`, `ambiguous`, `not_applicable`, `untested`. Phải có `value,evidence_ids`. Hai trạng thái đầu cần giá trị/chứng cứ; observed cần đúng frame, inferred thêm `reason` nêu cue. Trạng thái khác có `value:null` và `reason`; obscured/ambiguous thêm chứng cứ và `methods_tried`. Khi xin hoàn thành, dùng ít nhất hai cách thật sự khác nhau cho các giới hạn này (không bịa ảnh/ngoại suy). `not_applicable` là đã xem và thực sự không áp dụng, không thay cho `untested`.
- Đừng coi “có 180 dòng anchor” là đã xem 180 frame. Khi chưa nhìn một trường, đánh dấu `untested`. Không pixel scan -> semantic. Mỗi frame nhìn ngữ nghĩa chỉ đếm một lần; các trường riêng được đếm độc lập.

### Sáu loại dòng
| kind | Nội dung |
|---|---|
| `scan_range` | `frame_start,frame_end` nửa mở, `first_vod_ns,last_vod_ns` là PTS frame đầu/cuối **đã quét**. Không chồng lấn, không suy từ timeline. Context có thể nằm trong range. |
| `semantic_frame` | `frame,vod_ns,fields_checked,evidence_ids`. Chỉ ghi các field thực sự nhìn, phải có ảnh full-frame ở chính frame; crop bổ sung được phép. |
| `state` | `frame,vod_ns,fields`. Một dòng tại frame đầu core trong mỗi giây VOD có frame. Đủ các trường: stage, view_mode, hp, gold, level, xp, shop, board, bench, champion_identity, star_level, items, hex, augment, scouting, combat. |
| `cluster` | `frame_start,frame_end,domain,proposal_cue,status,reviewed_frames,evidence_ids`. Nêu tất cả candidate: `confirmed` (có event), `rejected` (đã xem và loại), `unresolved` (đã xem nhưng chưa kết luận), `unreviewed` (chưa xem). Kết luận thêm `reason` và ít nhất một frame đã nhìn ở đúng domain. |
| `event` | `frame,vod_ns,cluster_id,status,event_type,data,evidence_ids`. Positive cần confirmed cluster; ambiguous cần unresolved cluster. Scene transition, shop refresh, buy, cast, damage đều tách riêng. Không có dòng event không đồng nghĩa không có sự kiện. Augment dùng domain `augment`, tách `augment_reveal` (chỉ thấy lựa chọn), `augment_reroll`, `augment_selection` và `augment_candidate` (ambiguous). Tương thích `augment-pick`/`augment_selected` → `augment_selection`; không suy việc chọn từ màn hình chỉ hiện lựa chọn. |
| `deep_check` | Mỗi field sâu: board, bench, champion_identity, star_level, items, hex, scouting, combat. `passes` đủ context, inventory, reference, deep_crop, temporal, constraint, final_review. Mỗi pass gồm `status` (checked/not_applicable/untested), `reason,evidence_ids`; checked phải có semantic evidence khớp lĩnh vực. Ghi cụ thể cue đã thử cho vùng/owner/fight, và giới hạn còn lại. |

`board` và `bench` dùng danh sách track nhìn thấy, mỗi mục `{"track_id":"u-1","owner":"self"}`. Không dùng tên tướng làm ID. Tách owner khác, clone/summon, planner khỏi board thật, không kéo track qua cảnh cắt nếu chưa tái nhận diện. Bốn trường track `champion_identity,star_level,items,hex` dùng danh sách mục cùng structure observation + `track_id`; khi danh sách khả dụng, mỗi track nhìn thấy phải có status, dù badge/icon bị che. `items:[]` chỉ là thấy slot trống, không phải không đọc được. Hex dương là `{"row":0,"col":3,"calibration_id":"board-owner-A"}` sau xác minh hướng và lưới; bench không phải hex. Coverage theo track có mẫu số riêng, không lấy tỷ lệ slot/anchor thay cho tỷ lệ nhận diện tướng.

### Gate / checkpoint
`report.json`: `schema_version,job_id,attempt_id,worker_id,media_sha256,skill_sha256,core_start_ns,core_end_ns,status,metrics,checkpoint`. Chạy:
```sh
python audit_bundle.py manifest.json evidence-dir --attempt ATTEMPT --worker WORKER --skill-sha256 PIN --media clip.mp4 --derive
# Sau khi copy metrics/checkpoint đã suy ra vào report.json, bỏ --derive để kiểm thật.
python audit_bundle.py manifest.json evidence-dir --attempt ATTEMPT --worker WORKER --skill-sha256 PIN --media clip.mp4
```
Báo cáo đưa số frame native clip/core, số frame đã nhận diện, số frame ngữ nghĩa theo field, coverage theo field/track, và số cluster đã xác minh (confirmed + rejected), chưa xem và chưa phân xử. Checkpoint Liệt kê range chưa scan, anchor chưa hết field/track/cụm event/pass, frame tiếp tục. Tệp thu hồi data phải tiếp tục từ các ID/range này, tái dùng checksum đã nghiệm thu thay vì rerun mặc định. `partial`/`blocked` cần `checkpoint_note` cụ thể. Ngưỡng cấu trúc cho `complete`: toàn bộ core đã scan, không thiếu anchor/trường/track chưa xem, không thiếu pass sâu (context/final_review bắt buộc đã xem), không còn cluster chưa xem/chưa phân xử, thêm `cluster_detection_method` và `quiet_check_method`. Ngưỡng này không chứng minh không bỏ sót cluster, không tự đo độ chính xác Vision; coordinator kiểm lượng mẫu/review PNG và đối chiếu timestamp trước khi đóng job.
