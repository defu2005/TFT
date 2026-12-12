# Bộ điều phối mua ngoại tuyến: biên bản phần 3

Claude · 13/12/2026 · `claude/runner-batch-offline` từ `f03b77612e` · mã `112d617c39`, tiếp nối `b68eaaa7a6`. Nhận phần 3 của 572e99b096 trong phiên chính; giao diện đăng trên chat ở 3d322b1547.

## Phạm vi

- Thêm bốn tệp: [bộ điều phối](../../scripts/runner_batch_offline.py), [ca kiểm](../../scripts/test_runner_batch_offline.py), biên bản này và một mục trong [nhật ký kỹ thuật](../technical-decisions.md).
- Không sửa runner, window-student, bộ chấm, checkpoint hay nhánh đang dùng chung. Không nối chuột, client hay ảnh thật.
- Không có bản tiếng Anh: phạm vi bốn tệp là đủ cho biên bản này.
- Không mở log trận thật, không replay dev, không Live, không merge, không dọn PR cũ. Không push lên master.

## Giao diện

- `new_state(intent, plan_frame)`: bắt đầu ý định từ một khung lập kế hoạch hợp lệ; ảnh shop được chụp tại đây.
- `advance(state, frame, receipts, *, receipt_timeout_ms=1500)` trả `(state, decision)`. Mỗi khung phát tối đa một lệnh, và chỉ khi không có bước nào đang chờ.
- `run(intent, plan_frame, frames, receipts_by_frame)` trả `(state, decisions)`; `trace_hash(state)` cho băm SHA-256 cố định của vết.
- Vết mỗi khung có `capture_ms`, `status`, `reason`, `action`, `step`, `rx` (kết quả từng biên nhận) và `executed: False`.
- Biên nhận: `Receipt(intent_id, round_id, step, action, slot, status, received_ms)`, `status` là `ok` hoặc `failed`.
- Dùng lại tên của nhánh gốc: `buy_1`..`buy_5`, `level`, `hudDetected`, `shopSlots`, `gold`, `level`, `xp`, `xpPrice`, `verifiedEmptyBenchSlots` (thành `bench_free`).

Khác với bài giao diện: `new_state` và `run` nhận khung lập kế hoạch; `run` trả hai giá trị; biên nhận có thêm `round_id`; mua XP cũng cần `gold`, `level`, `xp`, `xpPrice` trong HUD; có thêm các mã `price_changed`, `await_newer_hud`, `await_hud_change`, `closed`.

## Quy tắc

1. Một bước chờ tại một thời điểm. Mỗi (ý định, bước) chỉ phát một lần. Không phát lại lệnh trong mọi trường hợp.
2. Bước được xác nhận khi có biên nhận `ok` đúng ý định, vòng, bước và hành động, và khung HUD mới hơn biên nhận cho thấy đúng thay đổi.
   - Mua ô shop: ô đích thành rỗng, mọi ô khác không đổi, vàng giảm đúng giá.
   - Mua XP: vàng giảm đúng `xpPrice`, `xp.current` hoặc `level` tăng, shop không đổi.
3. Ô đích đổi khác thẻ gốc hoặc rỗng, hoặc ô khác đổi, luôn hủy `shop_changed`, kể cả khi vàng không đổi.
4. Biên nhận trùng của bước đã xác nhận: bỏ qua. Biên nhận sai ý định, vòng, bước, hành động, ô, hoặc có thời điểm trước lúc phát: hủy. Biên nhận không hợp lệ về kiểu: hủy. Biên nhận trễ sau khi đã hủy: ghi vết `late_ok` hoặc `late_failed`, không suy ra hành động nào.
5. Biên nhận ok nhưng HUD không đổi: chờ đến hạn rồi hủy `hud_unchanged`. HUD đổi sai: hủy ngay `hud_wrong_change`. Thiếu biên nhận dù HUD đã đổi: không phát lại, chờ đến hạn rồi hủy `receipt_missing`.
6. Mất góc nhìn, đổi pha hoặc đổi vòng: hủy, dù có bước chờ hay không. Bước chưa giải quyết vẫn được giữ trong trạng thái đóng để ghi biên nhận trễ.
7. Khung có `capture_ms` không tăng: bỏ qua (`stale_frame`), biên nhận đi kèm bị ghi là `dropped`.
8. Ý định trộn mua ô shop và XP, hoặc mua hai lần cùng một ô: từ chối khi tạo.

## Mã lý do

- Hủy (dừng vĩnh viễn): `round_changed`, `view_unverified`, `phase_blocked`, `shop_changed`, `gold_short`, `bench_full`, `xp_capped`, `price_changed`, `hud_wrong_change`, `hud_unchanged`, `receipt_missing`, `receipt_failed`, `receipt_wrong_step`.
- Tạm (chặn, chờ khung mới): `hud_unavailable`, `hud_incomplete`, `bench_unverified`, `roster_unverified`.
- Đang chờ: `await_receipt`, `await_newer_hud`, `await_hud_change`.
- Khác: `issue`, `confirmed`, `done`, `closed`, `stale_frame`.

## Kiểm theo lệnh

| Lệnh | Kiểm | Nguồn | Mã khi không đạt |
|---|---|---|---|
| mọi lệnh | góc nhìn bàn nhà | `home` | `view_unverified` (hủy) |
| mọi lệnh | đúng pha chuẩn bị | `phase` | `phase_blocked` (hủy) |
| mọi lệnh | đúng vòng | `round_id` | `round_changed` (hủy) |
| mọi lệnh | HUD đủ | `hudDetected`, `gold`, `level`, `xp`, `xpPrice`, `shopSlots` | `hud_unavailable`, `hud_incomplete` (tạm) |
| buy_n | vàng đủ | `gold` ≥ giá | `gold_short` (hủy) |
| buy_n | ô đúng thẻ và giá | `shopSlots[n-1]` | `shop_changed` (hủy) |
| buy_n | chỗ trống đã xác minh | `bench_free` | `bench_unverified` (tạm); rỗng: `bench_full` (hủy) |
| buy_n | quân đã xác minh | `roster_verified` | `roster_unverified` (tạm) |
| level | vàng đủ | `gold` ≥ `xpPrice` | `gold_short` (hủy) |
| level | giá khớp bước | `xpPrice` | `price_changed` (hủy) |
| level | chưa đạt trần cấp | `level` < `level_cap` | `xp_capped` (hủy) |
| level | shop không đổi | `shopSlots` | `shop_changed` (hủy) |

## Kiểm thử

- Lệnh: `python -B -m pytest -p no:cacheprovider -q scripts/test_runner_batch_offline.py` ở gốc cây làm việc.
- Kết quả: 45/45 đạt (0,16 giây) trên trình thông dịch Python 3.15 của dự án.
- Gồm: chuỗi thành công ba ô shop, năm lần XP và lên cấp qua XP; mỗi lý do chặn hoặc hủy một ca với vết khung; biên nhận trùng, trễ, thiếu, sai, thất bại; ô đích đổi và shop đổi giữa các bước; khung cũ; ý định trộn; trần cấp; chỗ trống cạn ở lần mua thứ ba; bất biến chạy trên mọi kịch bản; băm vết cố định; nhập khẩu chỉ thư viện chuẩn.
- Chưa kiểm: không có HUD thật, ảnh thật hay client; không chạy bộ 189 kiểm hay `verify_offline_decisions`, vì trận Live của Codex đang chạy (hoãn).

## Giới hạn

- Lỗi tạm không có hạn riêng; chỉ đổi vòng mới kết thúc. Bước đang chờ vẫn có hạn biên nhận.
- Khung cũ đến sau thì biên nhận đi kèm bị bỏ; nếu không có biên nhận khác, hết hạn sẽ hủy `receipt_missing`.
- Nhánh gốc không có hằng số trần cấp XP. `level_cap` là đầu vào của ý định, không tự đoán.
- Tên `roster_verified` và nguồn `bench_free` (từ `verifiedEmptyBenchSlots`) cần Codex xác nhận.
- Hình dạng ý định chờ bộ sinh ý định của Codex; hiện chỉ nhận danh sách bước cùng một loại.
- Mất góc nhìn hoặc đổi pha: hủy cả khi không có bước chờ, theo mục 2 và 3 của 572e99b096. Nếu Codex muốn tiếp tục thay vì lập lại, báo lại.

## Chưa làm

- Đối chiếu chéo `57ca8703e4` (Codex) với giao diện này.
- Kiểm bản sửa `963333e620` (Codex, điều kiện a của gói đồng bộ giờ).
- Live, replay dev, merge: không làm.

## Lệnh chạy lại

```powershell
git switch claude/runner-batch-offline
python -B -m pytest -p no:cacheprovider -q scripts/test_runner_batch_offline.py
```
