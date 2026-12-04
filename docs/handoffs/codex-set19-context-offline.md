# Detector context Set 19 dùng offline

- Base #72 `f47f7e3d50c1f2150f2a05a54c3f5f190dc41939`, nhánh `codex/set19-context-offline`.
- Nguồn classifier `0644f72ba1c6c383787f6cdb0ecc147508e82b1b`. Đối chiếu hợp đồng context của runner #70 `a7b837929efe0b355fca56e0e4e11273e7ea8c25`.
- Fixture dùng ảnh tổng hợp tạo trong unit test. Live `NOT_RUN`.

## Hợp đồng

`ReplayContext(profile, frame_size).observe(crop, identity)` ở `scripts/set19_replay_context.py` nhận callback crop theo pixel và `FrameIdentity(stream_id, frame, pts, time_base, frame_size)`. Adapter kiểm định danh trước khi gọi classifier kế thừa từ commit nguồn. Một frame self/planning cần đủ dấu hiệu `capacity`, `arena`, `controls`. Hai frame liên tiếp đủ dấu hiệu mới trả `eligible: true`. Thấy scouting, combat, transition hoặc occluded thì đóng ngay theo thứ tự ưu tiên của classifier. Frame thiếu dấu hiệu cũng đặt lại xác nhận.

`schemas/tft.set19.replay-context-profile.v1.schema.json` mô tả object `replay_context`. Trường `aspect_ratio: [w,h]` bắt buộc khi có profile và được so bằng tích chéo với kích thước ảnh. Cùng tỷ lệ được phép scale. Mỗi nhóm có một hoặc nhiều anchor gồm `box: [x1,y1,x2,y2]` chuẩn hóa theo toàn ảnh, `signatures` gồm các mẫu xám 8×8 mã hex, `max_error` và `min_correlation`. Mỗi anchor phải khớp ít nhất một mẫu. Runtime kiểm thêm thứ tự tọa độ, crop tối thiểu 8×8 và độ tương phản của mẫu. Truyền `None` hoặc object rỗng trả `profile_missing` và luôn đóng. Profile có dữ liệu nhưng thiếu nhóm bắt buộc hoặc sai tỷ lệ bị từ chối tại khởi tạo.

OCR và detector lấy cùng envelope ảnh nguồn, cùng `stream_id`, frame/PTS, time base, geometry, `capture_started_ns` và `captured_ns`. Cả frame và PTS phải tăng. Bản lặp đúng cặp trả `duplicate_frame`, đặt lại xác nhận và giữ mốc tiến độ gần nhất. Sau bản lặp cần hai frame hợp lệ mới để xác nhận. Cặp lệch một tọa độ hoặc đi lùi trả `frame_order_invalid` và đặt lại xác nhận, giữ mốc tiến độ gần nhất của nguồn hiện tại. Thiếu định danh trả `frame_identity_missing` và đặt lại xác nhận.

Đổi stream, time base hoặc kích thước ảnh trả `frame_source_changed`. Frame báo đổi chỉ đặt mốc, rồi cần hai frame hợp lệ mới để xác nhận lại. Khi geometry đổi cùng tỷ lệ, detector tính lại crop. Geometry không khớp profile trả `frame_geometry_invalid`. Các trạng thái trên đều có `eligible: false` để caller thu hồi. Hai ảnh riêng có pixel giống nhau vẫn được tính khi cả frame và PTS tăng.

Test dùng OCR stub và detector thật trên cùng hai envelope synthetic, với PTS 2100/2150 và clock capture kết thúc 9/59 ms. Classifier trả `phase`, `view`, `eligible`, `reason` và `evidence`. Nhãn nguồn thuộc envelope. Adapter capture, decoder CLI, runner và dispatch nằm ngoài lát này.

## Kiểm thử và blocker

```sh
PYTHONPATH=scripts python3 -B -m unittest -v test_set19_replay_context test_set19_hud
python3 -m json.tool schemas/tft.set19.replay-context-profile.v1.schema.json
```

14 ca detector và 7 ca Set 19 HUD đạt. Hồi quy thứ tự kiểm lặp envelope cả khi đang chờ và khi đã xác nhận, chỉ tăng một tọa độ, đảo chiều, mất định danh, đổi stream/time base/geometry và xác nhận lại từ hai ảnh hợp lệ. Các ca còn lại kiểm profile, bằng chứng context và envelope/clock chung.

Profile replay upstream **chưa được hiệu chỉnh cho Windows**. Còn cần bộ crop và mẫu xám từ vùng client Set 19 Windows ở tỷ lệ hỗ trợ, ngân sách lỗi/ngưỡng tương quan, và mẫu đối chứng self/planning so với scout, combat, transition và occlusion. Sau đó mới xác minh liên kết frame, clock và context trên nguồn capture thật. Không đưa ảnh hoặc clip thật vào repo.
