# Bộ dữ liệu TFT từ VOD

`tft.vod.dataset.v1` dùng để lưu trạng thái kinh tế và sự kiện đã gắn nhãn từ một bản ghi VOD. Đầu vào hiện tại là các attempt đã submit ở TFT VOD Factory, có `timeline.jsonl`, `events.jsonl`, `evidence.json`, receipt và manifest cắt clip. Các job phải có cùng hash bản ghi nguồn, gốc đồng hồ và time base. Chuyển đổi từng bản ghi riêng nếu cùng VOD có nhiều lần tải hoặc cắt với đồng hồ khác nhau.

## Cách tạo mẫu

Chạy từ gốc repo với Python 3.11+. `FACTORY_ROOT` là thư mục `vod-factory` lấy từ nhánh Factory. Mẫu Kiyoon dùng hai core liên tiếp từ commit Factory `342d447`.

```sh
python3 scripts/normalize-vod-dataset.py "$FACTORY_ROOT" twitch/2940354550 \
  twitch-2940354550-a377178292-0000 twitch-2940354550-a377178292-0001 \
  > kiyoon-economy-v1.json
```

Để tái tạo mẫu có nhãn shop, dùng cùng source và hai job `twitch-2940354550-a377178292-0002`, `twitch-2940354550-a377178292-0003` trong một lần chạy riêng. Job có thể có khoảng trống giữa các core. Chuyển đổi giữ nguyên những khoảng trống đó.

## Hợp đồng V1

| Thành phần | Nội dung |
|---|---|
| `source`, `match_id`, `set`, `patch` | ID và URL VOD. Bộ chuyển đổi hiện giữ trận, set và patch là `null` vì manifest Factory đang dùng thiếu trường xác minh tương ứng. Một bản ghi có thể chứa nhiều trận. |
| `clips` | Job, attempt, SHA-256 của nguồn, clip, manifest và các tệp chú thích theo receipt, time base, mốc neo VOD và khoảng core nửa mở `[start,end)`. |
| `timeline` | Một dòng cho mỗi anchor có trong đầu vào. Mỗi dòng có `gold`, `level`, `hp`, `stage`, `round`, `xp`, `timer_s` và năm trường `shop_slot_1` đến `shop_slot_5`. `stage` và `round` là số nguyên. XP là `{current,needed}`. |
| `events` | Loại đã chuẩn hóa (`buy`, `buy_xp` và các loại khác từ nguồn), loại gốc, trạng thái, bằng chứng, chi tiết của nhãn và các biên kết thúc nếu có. `vod_ns` là lúc nhìn thấy đầu tiên với event observed. Event suy luận giữ timestamp khai báo và chi tiết khoảng bất định của nguồn. Event UI giữ loại riêng. |
| `evidence` | Tham chiếu ảnh theo cặp `(job_id,id)`, gồm frame và hash ảnh do attempt ghi. Ảnh context được phép làm chứng cứ cho sự kiện thuộc core. |
| `coverage`, `quality` | Đếm trạng thái theo trường trên các anchor xuất ra. Mẫu chưa được đối chiếu lại với media gốc hoặc nhãn độc lập có `training_eligible: false` và `accuracy: null`. |

Mỗi trường timeline có `status`, `value`, `evidence_ids` và `reason`. `observed` và `inferred` mang giá trị. `obscured`, `ambiguous`, `untested`, `not_applicable` và `conflict` mang `null`. Giá trị 0 hợp lệ. Ô shop thấy rõ là trống dùng `{"kind":"empty"}`. Tướng và thẻ đặc biệt có `kind` lần lượt là `champion` và `offer`, với `id`, `name`, `cost` và `price` có thể khuyết. Chỉ ghi `price` khi nguồn có giá, giữ `cost` theo nhãn nguồn.

`frame` là chỉ số 0-based trong clip, `source_frame` là chỉ số trong bản ghi nguồn. `source_pts` giữ tick gốc. `vod_ns` được đối chiếu với `source_origin_ns + round(source_pts × source_time_base × 10⁹)` bằng số hữu tỉ. Độ tin cậy của mốc tuyệt đối nằm trong `source_anchor_note`. Mọi giá trị `observed` phải trỏ tới metadata bằng chứng đúng frame. Receipt kiểm tra nội dung tệp chú thích. Tình trạng xác minh pixel gốc được ghi riêng.

V1 phục vụ replay và audit kinh tế, với phạm vi đọc được trên từng mốc. Các trường chi tiết về đội hình, trang bị, sao, vị trí, giao tranh và từng lượt cast vẫn nằm trong hợp đồng Vision của Factory. Khi mở rộng, cần thêm kiểu dữ liệu, bằng chứng và tiêu chí đầy đủ theo từng trường. Trước khi tạo tập train, cần ghép và xác minh biên trận cùng set/patch, đối chiếu bằng chứng và chia train/validation/test theo trận hoặc nguồn, giữ các clip chung trận trong cùng một split.

[Chuẩn chú thích Factory](https://github.com/defu2005/TFT/blob/342d447/vod-factory/docs/DATA-STANDARD.md) · [Bàn giao mẫu Kiyoon](https://github.com/defu2005/TFT/blob/342d447/vod-factory/PILOT.md)
