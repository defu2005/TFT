# Hàng đợi nhặt đồ: giao diện và bàn giao (VI)

Nhánh `claude/loot-pickup-multi`, gốc `a4301481c7`. Mô-đun và test nằm trong chuỗi commit của nhánh này; tài liệu này là bản bàn giao cho phía tích hợp.

Bản tiếng Anh: `docs/handoffs/loot-queue-EN.md`.

## Phạm vi

- Thêm: `packages/local-vision/tft_local_vision/loot_queue.py` và `packages/local-vision/tests/test_loot_queue.py`.
- Không đổi: `loot_orb.py`, `loot_receipt.py`, `window-student.py`, trình chạy, lớp bọc.
- Hàng đợi không nhận khung hình, không di chuyển chuột và không đọc trạng thái cửa sổ. Bên gọi làm cả ba việc và truyền kết quả vào.

## Giao diện

```
default_config(**overrides)  -> từ điển cấu hình (ValueError nếu khóa lạ hoặc không hợp lệ)
new_state(config=None)       -> từ điển trạng thái (advance không sửa nó)
enumerate_candidates(registry, frame, *, limit=8, merge_radius=9) -> danh sách ứng viên, hoặc None
observation(registry, frame, hud, *, t, same_round=True, inventory=None, limit=8) -> bản ghi quan sát
advance(state, obs, receipts=None) -> (trạng thái mới, quyết định)
```

- `registry`: một `LootRegistry` có `templates` là các cặp `(LootTemplate, dispatchable)`. Chỉ lớp có `dispatchable=True` mới được click.
- `frame`: phải khớp `size` của từng mẫu, nếu không thì góc nhìn là `unclear`.
- `hud`: từ điển gồm `hudDetected` (bool), `gold` (int), `level` (int) và `xp` (dict). Không có mốc HUD hợp lệ thì hàng đợi chờ với lý do `no_hud_baseline` và không click gì.
- `t`: mili-giây, không giảm giữa các lần gọi. `t` nhỏ hơn sẽ gây `ValueError`.
- `inventory`: tuple các ID ô đang có đồ, hoặc `None` khi bên gọi chưa đọc.
- `receipts`: danh sách `{"track": id, "t": ms}`, gửi sau khi bên gọi đã thật sự phát click.

Các loại quyết định:

- `{"type": "click", "track", "point": [x, y], "attempt", "settled"}`: phát click này ngay.
- `{"type": "wait", "reason", "settled"}`: `reason` là một trong `round_changed`, `view_unclear`, `in_flight`, `settled`, `no_hud_baseline`.
- `{"type": "idle", "settled"}`: không có mục tiêu đủ điều kiện.

Sự kiện kết thúc (danh sách `settled`, mỗi phần tử có `track`, `status`, `sent`, `t`):

| trạng thái | nghĩa | tính một lần thử |
|---|---|---|
| `picked_gold` | vàng HUD tăng `goldDelta`, ổn định qua hai khung | không |
| `picked_inventory` | đúng một ô túi mới và ổn định (`inventorySlotAdded`) | không |
| `gold_source_unverified` | vàng rời: vàng quan sát được là `goldObservedDelta`, không tính là thưởng của nó | không |
| `ambiguous_reward` | cấp hoặc xp đổi trong lúc bay | không |
| `target_disappeared` | mục tiêu vắng qua hai khung | không |
| `no_observed_effect` | mục tiêu còn thấy khi hết hạn; lệch tâm | có |
| `no_effect_exhausted` | còn thấy sau `max_attempts` | có |
| `dispatch_unacknowledged` | không có biên nhận trước hạn | không |
| `uncertain_timeout` | bằng chứng không rõ trong hai lần cửa sổ | không |
| `ambiguous_round` | đổi vòng trong lúc bay | không |

## Quy tắc cho bên gọi

1. Phát tối đa một click cho mỗi quyết định, và chỉ khi `type` là `click`.
2. Ở lần quan sát kế tiếp, truyền `{"track", "t"}` trong `receipts` khi click đã đi. Thiếu biên nhận thì chuyến bay kết thúc là `dispatch_unacknowledged`.
3. Quyền click chỉ đến từ cờ dispatch của registry. Lớp chỉ quan sát được theo dõi và ghi nhật ký; không bao giờ click và không chiếm slot đang bay.
4. Truyền `sameRound` là `False` khi vòng đã đổi. Hàng đợi sẽ bỏ hết mục tiêu.
5. Vàng chỉ được tính khi HUD tăng vàng quan sát được trên hai khung liên tiếp, với cấp và xp không đổi.

## Ngưỡng (theo thang 1920; nhân với chiều rộng / 1920)

- Bán kính định danh 12 px: hai vật cùng loại trong 12 px là một mục tiêu mơ hồ, không click.
- Bán kính gộp 9 px cho các đỉnh trùng trong một khung.
- Cửa sổ biên nhận 3000 ms (mặc định, chưa hiệu chỉnh ở đây).
- Độ lệch lệch tâm (0,0), (0,24), (26,12), (-26,12); điểm lệch phải nằm trong biên 460–1320 × 220–680 và không được nằm trong bán kính định danh của ứng viên khác.
- Tối đa 3 lần thử cho mỗi mục tiêu; bia mộ 4000 ms; quá hạn sau 6000 ms.

Đo khoảng tách cặp (vật tổng hợp, bước một pixel): cặp gần hơn khoảng 10 px được liệt kê thành một đỉnh; ở 12 px được liệt kê thành hai ứng viên và không click; từ 13 px trở lên thì click. Test tham số hóa khóa 4, 8 và 12 px là không click, 16 và 40 px là click.

## Test

Chạy từ gốc repo (gói phải nằm trên đường import):

```powershell
$env:PYTHONPATH="packages/local-vision"; python -m pytest packages/local-vision/tests/test_loot_queue.py packages/local-vision/tests/test_loot_orb.py packages/local-vision/tests/test_loot_receipt.py -q
```

Kết quả tại đầu nhánh này: 40 đạt (28 test hàng đợi và 12 test loot cũ).

## Ca âm mà test bao phủ

- Lớp chỉ quan sát không bao giờ phát click và không chiếm slot đang bay.
- Cặp cùng loại trong 12 px không click.
- Mục tiêu bị xóa kết thúc là `target_disappeared`; vật bên cạnh không nhận biên nhận.
- Góc nhìn không rõ không làm mục tiêu già đi và không tính là không có tác dụng; `uncertain_timeout` chỉ xảy ra sau hai lần cửa sổ.
- Mất góc được ưu tiên hơn mất mục tiêu khi hết hạn.
- Còn thấy khi hết hạn: `no_observed_effect`, lệch tâm, tối đa 3 lần, rồi `no_effect_exhausted`.
- Lệch tâm sang vật khác bị từ chối và mục tiêu nghỉ với `relocation_blocked`.
- Điểm lệch ngoài biên không được click.
- Click không có biên nhận không tính là một lần thử.
- Mục tiêu đã nhặt không quay lại tại điểm đó trong 4000 ms.
- Mục tiêu trọng số thấp được phục vụ sau tối đa các mục tiêu khác đã đạt ngưỡng bỏ qua (giới hạn theo số lượt, không theo thời gian).
- Vàng của vàng rời là `gold_source_unverified`, không bao giờ là `picked_gold`.
- Đồ vào túi cần đúng một ô mới và ổn định; hai ô mới không phải một lần nhặt.
- Đổi vòng xóa các mục tiêu và kết thúc chuyến bay là `ambiguous_round`.
- Thiếu mốc HUD: không click.
- Thời gian đi lùi gây `ValueError`.

## Giới hạn

- Chỉ khung tổng hợp. Chưa có khung thật từ client, chưa chạy trực tiếp, chưa có checkpoint.
- Chưa nối với `window-student.py` hay trình chạy. Luồng biên nhận và việc phát chuột thuộc phía tích hợp.
- Cửa sổ biên nhận 3000 ms là mặc định của window-student và chưa được hiệu chỉnh ở đây.
- Túi do bên gọi truyền vào. `loot_receipt.inventory_slots` (chỉ 1920 × 1080) không được dùng.
- Độ lệch lệch tâm theo `loot_walk_point`; chưa kiểm với kích thước orb thật.
- Chưa có đường vàng đã xác minh (`gold_source_verified`); vàng rời vẫn chưa xác minh.
- Bộ tái hiện thanh 288 ca chưa chạy lại trên nhánh này. Không có gì đổi ở mã đó; `loot_orb.py` không đổi.
