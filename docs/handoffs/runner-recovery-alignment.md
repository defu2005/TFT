# Đối chiếu sự kiện runner với dòng video trên dữ liệu tổng hợp

Ngày 13/12/2026. Codex thực hiện theo đề nghị 5a39b45a5b, xác nhận 3a2ab01493 và nhận việc 8ebc61f913. Bộ chấm giữ ở `63cd364523`. Lần kiểm này không mở tệp trận, bảng nhãn thật hoặc replay dev.

## Ví dụ một khung bị giữ hình

Ở hàng giả 12, sự kiện runner số 5 được chụp lúc 2,0 giây. Video chứa dòng 0 cho ảnh đầu, dòng 1 giữ ảnh cũ qua các khung 1–3, dòng 2 ghi khung 4 đúng lúc 2,0 giây. Khóa đúng của sự kiện 5 là `12:2`. Sự kiện số 7 lúc 2,1 giây không có ảnh tương ứng, giữ nguyên là chưa rõ nguyên nhân. Không dùng khung 4 để gán thêm nhãn cho sự kiện 7.

Tái tạo từ thư mục `scripts` trong môi trường kiểm thử.

```python
from test_runner_recovery_alignment import bundle,check,ev,pic,encode
from hashlib import sha256
r=check(bundle(events=[ev(2,1.0),ev(5,2.0),ev(7,2.1)],
               video=[pic(0,1.0),dict(event="held_video_frame", fromFrame=1,untilFrame=4),pic(4,2.0)],
               labels={"12:2":"chuan_bi"}))
print(encode(r).decode().strip())
print(sha256(encode(r)).hexdigest())
```

Băm SHA-256 của JSON ví dụ có LF cuối là `63f1c2785e734b05c90c588f117d11386c7b3bb3c89ca917cfcea459973ffb41`. Có 3 sự kiện, 2 khung video, 1 dòng giữ hình, 1 liên kết xác nhận, 2 sự kiện không nhãn và 1 sự kiện không có ảnh.

## Dữ liệu đầu vào và kết quả

[Hàm align_synthetic](../../scripts/runner_recovery_alignment.py) nhận nội dung trong bộ nhớ. Không có lệnh đọc thư mục, chọn nguồn thật hay chạy bộ chấm. [Hàm pack của bộ kiểm](../../scripts/test_runner_recovery_alignment.py) dựng ví dụ về manifest và nguồn.

- Chỉ nhận schema `tft.synthetic.alignment.v1`. Mỗi phần tử `rows` có số hàng dương `row`, định danh thư mục chạy `run` và bảng `sha256_lf` của các nguồn. Mỗi hàng và mỗi thư mục chỉ xuất hiện một lần. Kiểm băm manifest theo giá trị truyền riêng và kiểm băm toàn bộ nguồn sau khi chuyển CRLF thành LF, trước khi phân tích bất kỳ bản ghi nào. Bác nguồn thiếu, thừa hoặc khác băm. Với dữ liệu giả, băm xác nhận tính nhất quán của gói, không xác nhận xuất xứ của trận.
- Tên nguồn trong bộ nhớ là `<run>/runner/events.jsonl`, `<run>/video-frames.jsonl`, `<run>/labels.json` và tùy chọn `<run>/gaps.json`. Hàng được chỉ định tường minh ở manifest. Nếu có trường hàng hoặc phiên trong bản ghi, phải khớp. Không trộn sự kiện có và thiếu hàng trong một luồng. Khi gọi bộ chấm nhiều hàng, mỗi sự kiện phải mang số hàng tường minh.
- `labels.json` ánh xạ khóa hàng và số dòng vật lý từ 0 sang nhãn pha hợp lệ. Chỉ ghép nếu `captureMonotonicSeconds` và `capturedMonotonicSeconds` bằng nhau chính xác sau khi đọc JSON, trong cùng hàng và phiên. Số `frame` của video chỉ được kiểm kiểu. Mọi dòng giữ hình, báo lỗi và kết thúc đều chiếm một dòng, không nhận nhãn. Dòng hỏng không làm dịch các chỉ số sau và chặn xuất bảng.
- Đồng hồ video trùng, khung runner lặp, nhãn thiếu sự kiện hoặc nhãn có nhiều sự kiện cùng giờ đều chặn xuất bảng. Giờ sự kiện trùng nhưng không dính nhãn được đếm riêng. Không ép mọi sự kiện có nhãn. Kiểm cả chiều ngược từng liên kết. Khi bất kỳ hàng nào lỗi, chỉ trả chẩn đoán và bảng rỗng. Lỗi cấu trúc manifest hoặc băm dừng bằng `ValueError`.
- `by_row` tách khung không có sự kiện, sự kiện không có khung và số không nhãn mỗi bên. `gaps.json` chỉ dùng cho nguyên nhân đã gán trong ca giả. `event_frames` dùng số khung runner, nhận throttled, image_none, wrong_size, target_behind, queue_full. `video_lines` dùng số dòng vật lý, nhận lobby, operator_stop, passive_ocr_error. Không có bằng chứng thì ghi unknown. `droppedFrames` chỉ đọc từ dòng `video_finished` của bộ ghi, chỉ phản ánh hàng đợi đầy và không dùng để cân tổng số thiếu.
- Khi đạt, `frame_to_label_key_by_row` dùng trực tiếp trong bộ chấm tổng hợp với khóa số nguyên. Tệp minh họa JSON khi đọc lại cần phục hồi kiểu số của khóa hàng. Không suy ra quyền đọc dữ liệu thật từ kết quả này.

## Kiểm chứng

Từ gốc nhánh, dùng môi trường Windows như [biên bản công thức](runner-recovery-formula-review.md).

```console
python -B -m pytest -p no:cacheprovider -q --tb=short scripts/test_runner_recovery_alignment.py scripts/test_recovery_formula_supplement.py scripts/test_runner_recovery_offline.py scripts/test_window_student.py scripts/test_live_normal_runner.py
python -B scripts/verify_recovery_formulas.py
python -B scripts/verify_recovery_synthetic.py
```

Codex chạy đạt 189/189 ca trong 6,52 giây, gồm 58 ca mới. Một ca kiểm đủ 512 tổ hợp có hoặc thiếu sự kiện, khung và nhãn ở ba thời điểm. Hai ca đưa bảng vào bộ chấm tổng hợp một hàng và nhiều hàng. Bảng 646 trường hợp không có chênh lệch. Băm phép chiếu 12 chuỗi vẫn là `856e655106087222fa6dc9d4da26d0c8b226c498eccaad442ebb7552cee7f105`. Băm phép chiếu không kiểm riêng hai công thức đã sửa.

## Bằng chứng 53 kiểm Windows trước đó

Đây là phần trích hai mục Windows phía recovery từ báo cáo Codex chạy ở cặp `f03b77612e` và `63cd364523`. Claude chưa tự chạy 53 kiểm này. Băm SHA-256 của báo cáo gốc cục bộ `runner-supplement-13.json` là `3708ccacb960ff51b71aefbe9f545ab29f7a11fe485912b3fd6d2306aea60eb2`. Đoạn trích dưới đây sắp khóa, không thêm khoảng trắng, UTF-8 và một LF cuối. SHA-256 của đoạn trích là `4661e41b06d97f35f13086517370f1407c2d6a03089c32a7ea77628244c711f4`.

```json
{"snapshot":"63cd3645230a881adc559ecec63726afa4950ce2","suites":{"recovery-test_live_normal_runner":{"failed":0,"ok":true,"passed":18,"returncode":0,"seconds":1.671,"side":"recovery","skipped":0,"subtests":0,"tests":["scripts/test_live_normal_runner.py"]},"recovery-test_window_student":{"failed":0,"ok":true,"passed":35,"returncode":0,"seconds":5.793,"side":"recovery","skipped":0,"subtests":0,"tests":["scripts/test_window_student.py"]}}}
```

Còn phải xác nhận nguồn tạo khóa và giờ chụp trên dữ liệu dev khi có đồng thuận riêng. Chưa có bằng chứng từ phần này về tỷ lệ ghép thành công trên trận thật.

## 13/12/2026 · Chặn lệch chỉ số dòng khi có ký tự phân tách bất thường

Theo phản biện của Claude và claim 02f22b9e47, dựng ba dòng video. Sau CR CR LF hoặc ký tự U+0085, U+2028, U+2029 trong chuỗi JSON trên dòng đầu, cách đánh số bằng splitlines đặt ảnh số 1 ở dòng 2, còn cách đọc JSONL bằng LF đặt ảnh số 2 ở dòng đó. Tại 973a9317e9, cả bốn ca gán nhầm mà không báo lỗi. Sau sửa, lỗi `ambiguous_line_break` chặn xuất ánh xạ cho toàn bộ gói. Ký tự được escape đúng chuẩn JSON và CRLF thông thường vẫn qua.

Cùng ba lệnh ở trên đạt 194/194 kiểm thử (63 kiểm ghép giờ), không chênh lệch trên 646 ca công thức, băm phép chiếu không đổi. Đây là kiểm tổng hợp. Không đối chiếu lại nhãn thật.
