# Schema đầu vào TFT Coach từ VOD

Dùng [`tft.vod.input.v1`](../schemas/tft.vod.input.v1.schema.json) làm hợp đồng cho dữ liệu trích từ video trước bước dựng dataset. Một tệp JSON chứa một đoạn của một trận và một góc nhìn người chơi. Clip dài có thể chia thành nhiều tệp với core riêng. Khi chưa xác minh biên trận hoặc danh tính người chơi, để ID tương ứng là `null`.

| Khối | Dữ liệu đầu vào |
|---|---|
| `source` | ID và URL VOD, SHA-256 của clip, luồng video, kích thước, số frame, PTS đầu, time base, phạm vi core và mốc VOD nếu có. |
| `producer`, `match` | Phiên bản công cụ đọc, phương pháp đọc, ID trận và người chơi đã giả danh, set và patch kèm bằng chứng. |
| `snapshots[]` | Frame/PTS, chế độ nhìn, stage, round, phase, timer, vàng, HP, cấp, XP, đúng năm ô shop theo thứ tự trái sang phải, board, bench, tộc hệ, lõi và bàn đối thủ đang quan sát. |
| `events[]` | Các lần mua, bán, roll, mua XP, nâng sao, xếp cờ, gắn đồ, chọn lõi, scout và giao tranh. Mỗi event có bằng chứng, mốc bắt đầu hiện trên hình hoặc khoảng thời gian còn bất định. ID snapshot trước và sau có thể để trống nếu chưa có đúng mốc. |
| `evidence[]` | ID, frame/PTS, mã băm và tên asset của ảnh/crop. Bằng chứng tham chiếu ngoài video có loại riêng. Asset dùng tên tương đối trong bộ bằng chứng. |

Mỗi quan sát có dạng `{status, value, evidence_ids, reason}`. `observed` và `inferred` cần giá trị và bằng chứng. `obscured`, `ambiguous`, `untested`, `not_applicable` và `conflict` giữ `value: null` và lý do. Trường đã thấy có thể mang giá trị `0`. Ô shop thấy trống ghi `{"kind":"empty"}`. Thẻ tướng và thẻ đặc biệt có `kind` riêng. Bậc tướng và giá mua là hai quan sát độc lập. Khi biết tên hiển thị nhưng chưa xác minh ID theo patch, điền tên và để ID trống. Đội hình nhìn được một phần dùng `enumeration: "partial"` và giữ danh sách những quân đã thấy. Chỉ dùng danh sách rỗng khi thấy đủ để xác nhận trống.

`self.item_inventory` là quan sát tùy chọn về đồ chưa gắn trên khay. Khóa ô là chỉ số từ 0 theo thứ tự khay hiện trên màn hình. Ô có đồ nhưng chưa rõ tên có giá trị định danh thiếu quan sát. Với `partial`, ô không ghi vẫn chưa biết. Với `complete`, một danh sách ô có đồ rỗng xác nhận khay trống. Khi không xác định được khay, dùng trạng thái thiếu quan sát và `value: null`. Đồ đã gắn lưu trong `unit.items`. [Ca VOD trang bị](handoffs/set19-item-inventory.md)

Khi bảng chọn lõi hiện, `self.augment_offer` có thể ghi ba lựa chọn và trạng thái nút reroll từng ô. Lõi đã sở hữu nằm trong `self.augments`. Bảng tạm ẩn giữ giá trị thiếu quan sát thay vì ba ô rỗng. [Ca VOD chọn lõi](handoffs/set19-augment-offers.md)

`self.reroll_price` là quan sát tùy chọn về giá trên nút roll. Giá 0 là lượt miễn phí đã quan sát. Để giá chưa biết ở trạng thái thiếu nếu nút bị che. Giá trên nút là đầu vào, còn chênh lệch vàng sau giao dịch là bằng chứng để gắn nhãn sự kiện.

`frame` đếm từ 0 trong clip, `pts` là tick gốc. `time_base` là cặp `[tử số, mẫu số]` theo giây trên mỗi tick. Nếu có mốc VOD, cộng thời gian chênh theo PTS từ mốc neo để tính thời gian VOD. Không lấy số frame chia FPS. Core dùng khoảng nửa mở. Chỉ ghi snapshot và sở hữu event trong core, dùng frame context ngoài core làm bằng chứng khi cần. Với event `bounded`, `from` và `through` là hai biên bao gồm. `first_visible` ghi thời điểm nhìn thấy thay đổi, thời điểm input thực tế có thể sớm hơn.

## Kiểm tra trước khi nạp

JSON Schema kiểm hình dạng, kiểu dữ liệu và quan hệ giữa trạng thái với giá trị. Khi có media và các bảng tham chiếu, tầng ingest còn cần kiểm:

- ID snapshot, event và evidence duy nhất trong từng bảng. Mọi tham chiếu phải phân giải được về đúng record.
- Frame nằm trong clip, frame/PTS khớp nguồn, core hợp lệ, các khoảng thời gian có thứ tự, checksum khớp byte video và ảnh.
- Chứng cứ của trường nhìn thấy tại snapshot trỏ đúng frame. Các bằng chứng nhận dạng từ catalog, trước/sau hành động và qua thời gian giữ đúng nguồn. Bàn đang scout phải giữ owner của bàn.
- Khi tạo mẫu học quyết định, dùng snapshot trước hành động cho feature. Trạng thái sau hành động và kết quả giao tranh dùng làm nhãn. Chia tập theo trận và giữ các clip của cùng trận trong một split.

[Mẫu đầu vào](../src/data/fixtures/vod-input-v1.example.json) là fixture tổng hợp cho schema, dùng ID và checksum minh họa. Có thể kiểm hình dạng từ thư mục gốc với Python và `jsonschema`.

```sh
python3 - <<'PY'
import json
from pathlib import Path
from jsonschema import Draft202012Validator

schema = json.loads(Path("schemas/tft.vod.input.v1.schema.json").read_text())
record = json.loads(Path("src/data/fixtures/vod-input-v1.example.json").read_text())
Draft202012Validator.check_schema(schema)
Draft202012Validator(schema).validate(record)
PY
```
