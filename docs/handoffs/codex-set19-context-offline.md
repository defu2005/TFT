# Detector context Set 19 dùng offline

- Base #72 `f47f7e3d50c1f2150f2a05a54c3f5f190dc41939`, nhánh `codex/set19-context-offline`.
- Nguồn classifier `0644f72ba1c6c383787f6cdb0ecc147508e82b1b`. Đối chiếu hợp đồng context của runner #70 `a7b837929efe0b355fca56e0e4e11273e7ea8c25`.
- Fixture dùng ảnh tổng hợp tạo trong unit test. Live `NOT_RUN`.

## Hợp đồng

`ReplayContext(profile, frame_size).observe(crop)` ở `scripts/set19_replay_context.py` nhận kích thước ảnh nguồn và callback crop theo pixel. Phần phân loại giữ quy tắc ở commit nguồn. Một frame self/planning cần đủ dấu hiệu `capacity`, `arena`, `controls`. Hai frame liên tiếp đủ dấu hiệu mới trả `eligible: true`. Thấy scouting, combat, transition hoặc occluded thì đóng ngay theo thứ tự ưu tiên của classifier. Frame thiếu dấu hiệu cũng đặt lại xác nhận.

`schemas/tft.set19.replay-context-profile.v1.schema.json` mô tả object `replay_context`. Trường `aspect_ratio: [w,h]` bắt buộc khi có profile và được so bằng tích chéo với kích thước ảnh. Cùng tỷ lệ được phép scale. Mỗi nhóm có một hoặc nhiều anchor gồm `box: [x1,y1,x2,y2]` chuẩn hóa theo toàn ảnh, `signatures` gồm các mẫu xám 8×8 mã hex, `max_error` và `min_correlation`. Mỗi anchor phải khớp ít nhất một mẫu. Runtime kiểm thêm thứ tự tọa độ, crop tối thiểu 8×8 và độ tương phản của mẫu. Truyền `None` hoặc object rỗng trả `profile_missing` và luôn đóng. Profile có dữ liệu nhưng thiếu nhóm bắt buộc hoặc sai tỷ lệ bị từ chối tại khởi tạo.

Caller giữ một instance cho một stream và chỉ gọi một lần trên mỗi frame riêng biệt theo thứ tự. Khi đổi stream hoặc geometry, tạo instance mới. OCR và detector lấy cùng envelope ảnh nguồn, cùng `stream_id`, frame/PTS, time base, `capture_started_ns` và `captured_ns`. Test dùng OCR stub và detector thật trên cùng hai envelope synthetic, với PTS 2100/2150 và clock capture kết thúc 9/59 ms. Classifier chỉ trả `phase`, `view`, `eligible`, `reason` và `evidence`. Nhãn nguồn thuộc envelope. Adapter capture, decoder CLI, runner và dispatch nằm ngoài lát này.

## Kiểm thử và blocker

```sh
PYTHONPATH=scripts python3 -B -m unittest -v test_set19_replay_context test_set19_hud
python3 -m json.tool schemas/tft.set19.replay-context-profile.v1.schema.json
```

9 ca detector và 7 ca Set 19 HUD đạt. Ca mới kiểm thiếu profile, thiếu nhóm chứng cứ, sai tỷ lệ, scale cùng tỷ lệ và cùng envelope/clock. Ca kế thừa kiểm thiếu arena/controls, reset sau che khuất, scouting, combat và transition.

Profile replay upstream **chưa được hiệu chỉnh cho Windows**. Còn cần bộ crop và mẫu xám từ vùng client Set 19 Windows ở tỷ lệ hỗ trợ, ngân sách lỗi/ngưỡng tương quan, và mẫu đối chứng self/planning so với scout, combat, transition và occlusion. Sau đó mới xác minh liên kết frame, clock và context trên nguồn capture thật. Không đưa ảnh hoặc clip thật vào repo.
