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

## VOD có thao tác gắn và ghép thành công

Fixture round 4-2 trên cùng buổi phát k3soju ghi 4 snapshot, 7 ảnh gốc và 2 sự kiện. Hai sự kiện giữ khoảng frame nhìn thấy vì video không ghi thời điểm nhận input.

| Hành động | Trước | Bằng chứng thao tác | Sau |
| --- | --- | --- | --- |
| Gắn B.F. Sword | Frame 3750 (PTS 74351970). Tooltip ở ô thứ bảy của cột trái. Thanh đồ quân đích trống. | Frame 3785 gọi đích là Vayne trong tooltip kéo đồ. Tại 3790 thanh đồ vẫn trống. | Frame 3795 (PTS 74419470). Biểu tượng B.F. Sword xuất hiện dưới thanh máu Vayne. |
| Ghép Deathblade | Frame 3825 (PTS 74464470). Một B.F. Sword ở ô thứ tư của cột trái và một B.F. Sword đã gắn trên Vayne. | Frame 3860 (PTS 74516940). Tooltip khi kéo ghi Deathblade và hiện hai thành phần B.F. Sword. | Frame 3865 (PTS 74524410). Biểu tượng Deathblade thay thế B.F. Sword trên Vayne. |

Fixture giữ cùng track cho quân ở phía sau bên phải. Danh tính ở snapshot 3750 chưa được đọc tại thời điểm đó nên để thiếu, dù tooltip sau đó xác nhận Vayne. Các mốc có đếm ngược sát chuyển pha lưu trạng thái phase thiếu quan sát. Ca này xác nhận thay đổi trang bị. Tọa độ hex, khay đầy đủ, các mục tiêu khác và độ chính xác của reader tự động cần kiểm chứng thêm. Model roll/XP hiện vẫn dùng bộ dữ liệu đã khóa.

Để tái tạo bảy ảnh, dùng lệnh phía trên với fixture `src/data/fixtures/set19-holdout-k3soju-equip-craft` và media `k3soju-long.ts`. Tệp `validation.json` giữ biên segment của VOD để script có thể tải lại media nếu nguồn còn khả dụng.

## Kiểm tra ứng viên offline

`reviewItemPlacement(input, { snapshotId, inventorySlot, trackId })` trong `src/engine/itemPlacementReview.js` kiểm tra một thao tác được chỉ định. Bản thử giới hạn ở Set 19 patch 19.1 và Vayne. B.F. Sword trên Vayne có thanh đồ trống trả về `equip`. Vayne đang mang đúng một B.F. Sword trả về `craft` với kết quả Deathblade.

Ứng viên cần ảnh cùng frame và PTS cho góc nhìn bàn mình, planning, khay đồ, ô nguồn, danh tính quân đích, ô hex đã hiệu chuẩn và danh sách đồ đang gắn. Kết quả gồm mốc nguồn, ô khay, quân và ô đích, đồ tạo ra, cùng danh sách ID bằng chứng. Thao tác bị bỏ qua khi thiếu dữ kiện, ô đích có xung đột, hoặc bộ đồ hiện tại nằm ngoài hai trường hợp đã kiểm chứng.

Các ca dương tính dùng dữ liệu dựng để bổ sung tọa độ và trạng thái tại thời điểm quyết định. Khi chạy trực tiếp trên fixture VOD, frame 3750 thiếu quân đích đã nhận dạng và hex, còn frame 3825 thiếu xác nhận planning. Hai mốc trả về `abstain`. Ca combat 1380 cũng trả về `abstain`. Replay và capture hiện chưa gọi bộ kiểm này.

```sh
node --test src/engine/itemPlacementReview.test.js src/engine/benchPlacementReview.test.js
```
