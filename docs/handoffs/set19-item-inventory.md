# Quan sát khay đồ Set 19

Fixture ghi hai ảnh gốc 1920×1080 ở 60 FPS trong VOD k3soju, round 4-5. Phiên bản 19.1 được suy luận từ ngày phát và nội dung trong trận. SHA-256 của clip, PTS gốc và SHA-256 của từng ảnh nằm trong fixture.

| Frame | PTS gốc | Quan sát |
| --- | ---: | --- |
| 820 | 280952910 | Planning. Tooltip ghi Chain Vest ở ô thứ ba từ trên xuống. Tooltip hiện các công thức có thể kết hợp. Fixture khóa danh tính một ô và đánh dấu khay là partial. |
| 1380 | 281792970 | Combat. Con trỏ mang một biểu tượng. Client hiện “This item can only be equipped during the planning phase”. Danh tính vật đang kéo và toàn bộ khay chưa xác định. |

Hai ảnh cung cấp căn cứ cho dữ liệu đầu vào. Để nghiệm thu hành động gắn hoặc ghép đồ, cần thêm ảnh trước và sau xác nhận quân đích, ô đồ đang có, vật liệu và kết quả. Fixture này có 0 sự kiện equip/craft.

Để xác minh từ media gốc đã lưu tên `planning-combat.ts`, dùng hàm trích ảnh hiện có. PTS frame 820 đo từ decoder vì nội suy theo 60 FPS sẽ lệch 60 tick.

```bash
python3 - /path/to/media-directory <<'PY'
from pathlib import Path
import runpy
import sys

tool = runpy.run_path("docs/validation/set19-vod-holdout.py")
fixture = Path("src/data/fixtures/set19-holdout-k3soju-items")
record, plan = tool["load"](fixture)
tool["evidence"](record, plan, Path(sys.argv[1]))
PY
PYTHONPATH=/path/to/python-deps python3 -m unittest scripts.test_set19_item_inventory
```
