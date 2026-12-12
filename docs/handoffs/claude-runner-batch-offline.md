# Bàn giao: bộ điều phối mua ngoại tuyến (phần 3)

- Nhánh: `claude/runner-batch-offline`, cắt từ `f03b77612e`. Không sửa `HANDOFF.md` ở gốc: đó là bàn giao của workstream trước trên cùng nền.
- Commit mã gần nhất: `d99ea124b4`. Commit tài liệu trước: `f99956e443`. Trước đó: `ea9d3ce472` (ca đỏ, chạy trên mô-đun cũ), `bb0cf076d1` (bàn giao trước khi sửa).
- Agent / người: Claude, phiên TFT chính, theo phần 3 của chat `572e99b096` và rà của Codex (`25e13e085d`, `e9b669f608`).
- Ngày: 2026-12-13.
- Trạng thái: xong mốc ngoại tuyến; chờ Codex rà commit và đối chiếu giao diện.

## Mục tiêu

Chạy chuỗi mua ô shop (ba lần) và mua XP (năm lần) trên dữ liệu giả, từng bước một. Mỗi bước chờ biên nhận và một khung HUD mới cho thấy đúng thay đổi. Không phát lại lệnh. Mỗi ca chặn hoặc hủy có vết theo khung.

## Đã xong

- Mô-đun thuần, chỉ thư viện chuẩn: [scripts/runner_batch_offline.py](../../scripts/runner_batch_offline.py). Commit `b68eaaa7a6`, sửa ở `112d617c39` và `d99ea124b4`.
- Ca kiểm: [scripts/test_runner_batch_offline.py](../../scripts/test_runner_batch_offline.py), 60 ca. Commit `18e94bdb99` thêm ca kiểm trượt cho HUD; `ea9d3ce472` thêm 13 ca theo rà của Codex, trong đó 10 ca trượt trên mô-đun cũ; `d99ea124b4` sửa mô-đun và viết lại ba ca XP cũ.
- Sửa theo rà của Codex: đặc tả XP (`25e13e085d`), biên nhận trễ và hạn 3000 ms (`e9b669f608`). Xem các mục Giao diện và Quyết định.
- Nhật ký kỹ thuật: một mục ngày 13/12 trong `docs/technical-decisions.md`.

## Kết quả đo

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Ca kiểm bộ điều phối, sau sửa | `d99ea124b4` | `python -B -m pytest -p no:cacheprovider -q scripts/test_runner_batch_offline.py` | 60 ca, dữ liệu giả dựng trong ca kiểm | 60/60 đạt, 0,16 giây | Tổng hợp. Không có HUD thật, ảnh thật hay nhãn tay; không đối chiếu nhãn. Không mẫu nào bị bỏ. |
| Ca kiểm trước sửa | `ea9d3ce472` | cùng lệnh | 61 ca | 51 đạt, 10 trượt | Các ca trượt là các điểm Codex nêu; kết quả đỏ này được ghi để thấy thứ tự đỏ rồi xanh. |

Bộ 189 kiểm thuộc cây `973a9317e9` và không được chạy lại trên nhánh này; nhánh không sửa tệp mã có sẵn. Chưa chạy `verify_offline_decisions` vì Codex yêu cầu không chạy tác vụ nặng trong lúc trận Live (`74c3c629f5`).

## Đang chạy

Không có tiến trình nào của nhánh này.

## Chưa xong / bị chặn

- Rà ngoại tuyến ba commit của Codex `91c128373d`, `de555a80e0`, `8779c9a760` (nhánh `codex/runner-input-1212`) và chạy lại v3b trên `963333e620`: đã làm trên dữ liệu tổng hợp; kết quả đăng trong chat, không phải phiếu Live hay merge.
- `57ca8703e4` của Codex (nhánh `codex/teacher-replay-offline`): chưa kiểm.
- Đối chiếu giao diện với bộ sinh ý định của Codex: chờ bản ghép của Codex.
- Chưa có HUD thật, chưa đo hạn trên máy thật.

## Yêu cầu dữ liệu

- Không có yêu cầu gửi đi. Giao diện đã đăng trên chat (`3d322b1547`) và Codex đã xác nhận (`25e13e085d`). Codex xác nhận cách hiểu lô XP ở `f99956e443` trong chat `3d06a4e9bd`.
- Không nhận dữ liệu thật.

## Giao diện

- `new_state(intent, plan_frame)` bắt đầu ý định từ một khung lập kế hoạch hợp lệ. Ảnh shop được chụp tại đây.
- `advance(state, frame, receipts, *, receipt_timeout_ms=3000)` trả `(state, decision)`. Mỗi khung phát tối đa một lệnh, và chỉ khi không có bước nào đang chờ.
- `run(intent, plan_frame, frames, receipts_by_frame, *, receipt_timeout_ms=3000)` trả `(state, decisions)`. `trace_hash(state)` cho băm SHA-256 của vết.
- `Frame(capture_ms, round_id, phase, home, hud, bench_free, roster_verified)`. Gọi bằng từ khóa để không lệch thứ tự.
  - `bench_free`: tuple chỉ số ô trống đã xác minh; `None` là chưa biết.
  - `roster_verified`: do người gọi đặt. `True` chỉ khi đối chiếu đã khớp trên HUD mới; mô-đun không tự suy.
- `Receipt(intent_id, round_id, step, action, slot, status, received_ms)`, `status` là `ok` hoặc `failed`. Chỉ số bước từ 0.
  - Biên nhận mua: `slot` phải bằng 1..5 đúng ô của bước.
  - Biên nhận XP: `slot` là `None`.
- `Intent(intent_id, round_id, steps, level_cap)`. Ý định XP bắt buộc có `level_cap` là số nguyên; ca giả dùng 10 theo `tft-sim/scripts/hud_policy.py`.
- Bước XP: không có `offer_id`, giá đúng 4. Bước mua: có `offer_id`.
- Vết mỗi khung: `capture_ms`, `status`, `reason`, `action`, `step`, `rx`, `executed: False`.
- Tên hành động và trường HUD lấy từ nhánh gốc: `buy_1`..`buy_5`, `level`, `hudDetected`, `shopSlots`, `gold`, `level`, `xp{current, needed}`, `xpPrice`.
- Mọi bước, kể cả mua ô shop, đều cần `gold`, `level`, `xp` (gồm `needed`), `xpPrice` trong HUD.

## Quyết định đã chốt

- Mỗi khung phát tối đa một lệnh, chỉ khi không có bước nào đang chờ xác nhận.
- Lỗi dừng (view, pha, vòng, vàng, chỗ trống, ô shop, giá, trần cấp) hủy ý định. Bước chưa giải quyết được giữ trong `state.pending` và `decision.step`, để biên nhận trễ được ghi vết; Codex phải coi bước đó có thể đã thực thi.
- Lỗi tạm (HUD thiếu, chưa xác minh chỗ trống hoặc quân) chỉ chờ khung mới.
- Không bao giờ phát lại lệnh. Biên nhận trễ sau khi hủy chỉ ghi vết (`late_ok`, `late_failed`).
- Hạn biên nhận mặc định 3000 ms, lấy từ `--shop-feedback-ms` mặc định của `scripts/window-student.py` (f03b77612e). Biên nhận tại hoặc sau hạn không được tính: ghi `late_ok` hoặc `late_failed` và bước kết thúc `receipt_missing`, kể cả khi HUD đã khớp. Khung HUD chụp tại hoặc sau hạn cũng không được tính; nhánh hết hạn ở dòng 1228 của `window-student.py` xử lý giống vậy.
- XP, theo `25e13e085d`: mỗi lượt trừ 4 vàng và cộng 4 XP. Nếu tổng `xp + 4` ≥ `needed` thì lên một cấp với phần dư `tổng - needed`; khi không lên cấp thì `needed` không được đổi. Lô XP dừng ngay khi lên cấp: trạng thái `stop`, lý do `level_up`, không phát bước sau. Riêng bước cuối cùng thì kết thúc là `done`.
- Ô đích đổi khác thẻ gốc hoặc rỗng, hoặc ô khác đổi, luôn hủy `shop_changed`, kể cả khi vàng không đổi.
- Mỗi ý định chỉ một loại (ô shop hoặc XP), mỗi ô tối đa một lần. Trộn loại, lặp ô, `offer_id` ở XP hoặc giá XP khác 4 thì từ chối khi tạo.
- Mất góc nhìn hoặc đổi pha: hủy, dù có bước chờ hay không.

## Rủi ro và giả định

- Chưa có HUD thật. Xác nhận mua dựa trên giả định: ô đích thành rỗng và vàng giảm đúng giá. Chưa đối chiếu với ảnh chụp thật.
- Hạn 3000 ms lấy từ dòng mặc định của cửa sổ shop, chưa đo trên máy thật.
- HUD xác nhận chụp sau hạn bị bỏ, dẫn đến `hud_unchanged`. An toàn (không gửi lại), nhưng có thể bỏ sót việc đã xảy ra.
- Lên cấp ở bước cuối cùng được ghi là `done`, không phân biệt với hoàn thành thường.
- Không có kiểm tra riêng cho `needed` ≤ 0. Đầu vào này do người gọi bảo đảm.
- Nhánh hết hạn sớm ở dòng 1229 của `window-student.py` (`f03b77612e`): trước hạn 0,35 giây, sau hai biên nhận không đổi, cửa sổ shop kết thúc sớm. Mô-đun chưa mô hình hóa nhánh này; chỉ mô hình hạn `>=` ở dòng 1228.
- Nhánh trần XP giữa lô (dòng 352–353 của mô-đun) chưa có ca kiểm riêng. `test_xp_capped_cancels_at_issue` chỉ kiểm trần lúc phát lệnh. Ca giữa lô `test_xp_cap_reached_mid_chain_cancels_before_second_buy` (ở `ea9d3ce472`) đã xóa ở `d99ea124b4`, vì kịch bản lên cấp giữa lô nay dừng bằng `stop`/`level_up` trước kiểm tra trần, theo `25e13e085d`. Chưa chứng minh nhánh trần giữa lô không thể chạy.

## Cách tiếp tục

1. `git fetch origin` rồi `git log -n 3 --oneline origin/claude/runner-batch-offline`. Tip phải là `d99ea124b4` hoặc mới hơn.
2. Chạy ở gốc cây làm việc của nhánh: `python -B -m pytest -p no:cacheprovider -q scripts/test_runner_batch_offline.py`. Kết quả mong đợi: 60 đạt.
3. Đọc trước: `scripts/runner_batch_offline.py` (`_verdict`, `_apply_receipts`, `advance`) và mục Giao diện ở trên.

## Ràng buộc

- Không sửa: runner, `scripts/window-student.py`, bộ chấm, checkpoint, nhánh đang dùng chung.
- Không tự thêm claim trong `docs/agents/claims.md`. Phạm vi theo chat `572e99b096`.
- Không replay dev, Live, merge hay mở PR. Không push lên master.
