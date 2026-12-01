# Runbook audit tft-vod-vision 0.2.0-rc1

RC1 là **ứng viên audit**, chưa phát hành và không thay [pin pilot đang đăng ký](../skills/version.json). Repo có [ZIP RC1 nguyên bản](../skills/dist/tft-vod-vision-0.2.0-rc1.zip) để gửi cho worker và [toàn bộ mã, tài liệu, schema, test](../skills/candidates/0.2.0-rc1/) để xem hoặc chạy trực tiếp. Lấy đúng ZIP đã pin; đừng tự nén lại rồi dùng cùng hash. Clip, manifest của job và checkpoint vẫn được bàn giao riêng.

| Phạm vi băm | SHA-256 |
|---|---|
| Toàn bộ ZIP `tft-vod-vision-0.2.0-rc1.zip` | `8a13b2d19f08aa47a3eb800f7b7bfd8c433c0652dc304b56b9ddb9236437a59a` |
| Bytes của `tft-vod-vision/SKILL.md` bên trong ZIP | `e4990296d0726bdc13803fca07d3f5eb5f0a598334de2840ad93884ff4fc8ff9` |

Xem [metadata phiên bản](../skills/candidates/0.2.0-rc1/version.json), [chuẩn dữ liệu](DATA-STANDARD.md) và [báo cáo rollout](../audit/rc1-rollout.json). Báo cáo rollout là ảnh chụp lịch sử: 7 gói đạt kiểm tra cấu trúc, 0 gói qua cổng chất lượng tại thời điểm ghi.

## Worker: nhận → kiểm bytes → đọc → nộp

1. Xác nhận lease của job và attempt hiện hành trước khi bắt đầu. Nhận MP4, manifest và checkpoint. Mở **bytes MP4**, so SHA-256, thông số video và một PTS thật; nhìn tên file hay vài ảnh không phải mở video. Nếu thiếu media, ghi `blocked` cùng lỗi cụ thể.
2. Tính lại hai SHA Skill từ file thực; lệch thì dừng báo coordinator. Dùng lại vùng scan và kết quả hợp lệ trong checkpoint. Chỉ trích thêm vùng cần xem; giữ timestamp gốc, không điền số liệu từ metadata thay cho Vision.
3. Nộp gói Vision v1 đúng [hợp đồng](../skills/candidates/0.2.0-rc1/references/worker-v1.md), có căn cứ theo từng field. Ghi vùng chưa scan, anchor thiếu, cluster chưa xem/chưa kết luận, và khâu kiểm sâu còn thiếu. Nộp dưới attempt hiện tại, không chép đè receipt hay file của attempt khác.
4. Chạy validator đã pin **hai lượt**: lượt dẫn xuất để lấy metrics/checkpoint, lượt thật sau khi cập nhật report. Chạy từ thư mục `vod-factory/`; thay các đường dẫn và ID mẫu bằng giá trị thật:

```sh
ZIP=/path/to/tft-vod-vision-0.2.0-rc1.zip
sha256sum "$ZIP"
unzip -p "$ZIP" tft-vod-vision/SKILL.md | sha256sum

AUDIT=skills/candidates/0.2.0-rc1/scripts/audit_bundle.py
PIN=e4990296d0726bdc13803fca07d3f5eb5f0a598334de2840ad93884ff4fc8ff9
python "$AUDIT" /path/to/manifest.json /path/to/bundle \
  --attempt ATTEMPT --worker WORKER --skill-sha256 "$PIN" --media /path/to/clip.mp4 --derive
# Cập nhật metrics và checkpoint của report.json theo lượt dẫn xuất.
python "$AUDIT" /path/to/manifest.json /path/to/bundle \
  --attempt ATTEMPT --worker WORKER --skill-sha256 "$PIN" --media /path/to/clip.mp4
```

## Coordinator: ranh giới nghiệm thu

| Khái niệm | Có nghĩa là | Không có nghĩa là |
|---|---|---|
| `submitted` | Đã nhận kết quả theo registry. | Đã kiểm đúng ngữ nghĩa. |
| Validator `valid:true` | File, hash, schema, PTS và số đếm phù hợp các kiểm tra máy. | Clip đủ dữ liệu; một gói `partial` vẫn có thể hợp lệ. |
| `complete` / `quality_gate_pass:true` từ validator | Qua điều kiện cấu trúc để xem xét hoàn thành. | Được tự động nhận vào dataset. |
| Nghiệm thu chất lượng | Coordinator kiểm mẫu độc lập và ghi quyết định gắn với job, attempt và hash kết quả cụ thể. | Được thừa kế khi worker sửa hoặc thay file. |

Kiểm lại SHA gói và validator bằng manifest/media thật. Đối chiếu PNG mẫu với clip gốc, bao gồm mốc biên core, chuyển camera, trạng thái yên và các nhãn khó hoặc có tranh cãi. Nếu thiếu neo, lỗi nhận diện hoặc chưa kiểm đủ, giữ `partial`/`blocked`. Giữ mọi bản checkpoint khác nội dung; chỉ bỏ bản trùng khi đã xác minh hash toàn file, không dựa vào tên.

**Lưu ý về công cụ hiện tại:** `tools/merge.py` của pilot kiểm receipt, SHA và biên core cho job `submitted`; nó **chưa cưỡng chế nghiệm thu RC1**. Không dùng lệnh merge mặc định để xuất dataset huấn luyện từ các job chưa nghiệm thu. Trạng thái nhận file và quyết định chất lượng phải được đối chiếu riêng. Tài liệu này không đổi hành vi merge, intake, registry hoặc phiên bản Skill.
