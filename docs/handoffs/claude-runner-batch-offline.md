# Bàn giao: bộ điều phối mua ngoại tuyến (phần 3)

- Nhánh: `claude/runner-batch-offline`, cắt từ `f03b77612e`. Không sửa `HANDOFF.md` ở gốc: đó là bàn giao của workstream trước trên cùng nền.
- Commit mã gần nhất: `18e94bdb99` (tiếp nối `112d617c39` và `b68eaaa7a6`).
- Agent / người: Claude, phiên TFT chính, theo phần 3 của chat `572e99b096`.
- Ngày: 2026-12-13.
- Trạng thái: xong mốc ngoại tuyến; chờ Codex đối chiếu giao diện.

## Mục tiêu

Chạy chuỗi mua ô shop (ba lần) và mua XP (năm lần) trên dữ liệu giả, từng bước một. Mỗi bước chờ biên nhận và một khung HUD mới cho thấy đúng thay đổi. Không phát lại lệnh. Mỗi ca chặn hoặc hủy có vết theo khung.

## Đã xong

- Mô-đun thuần, chỉ thư viện chuẩn: [scripts/runner_batch_offline.py](../../scripts/runner_batch_offline.py). Commit `b68eaaa7a6`, sửa ở `112d617c39`.
- Ca kiểm: [scripts/test_runner_batch_offline.py](../../scripts/test_runner_batch_offline.py), 48 ca. Thêm ở `18e94bdb99`.
- Giao diện đã đăng trên chat ở `3d322b1547`. Bàn giao này đăng sau đó, theo SHA mới.
- Nhật ký kỹ thuật: một mục ngày 13/12 trong `docs/technical-decisions.md`.

## Kết quả đo

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Ca kiểm bộ điều phối | `18e94bdb99` | `python -B -m pytest -p no:cacheprovider -q scripts/test_runner_batch_offline.py` | 48 ca, dữ liệu giả dựng trong ca kiểm | 48/48 đạt, 0,19 giây | Tổng hợp. Không có HUD thật, ảnh thật hay nhãn tay, nên không đối chiếu nhãn. Không mẫu nào bị bỏ. |

Bộ 189 kiểm của tài liệu bàn giao 973a9317e9 và `verify_offline_decisions` không chạy trên nhánh này. Lý do: Codex yêu cầu không chạy tác vụ nặng trong lúc trận Live đang chạy (xem `74c3c629f5`). Việc này hoãn.

## Đang chạy

Không có tiến trình nào của nhánh này.

## Chưa xong / bị chặn

- Đối chiếu giao diện với bộ sinh ý định của Codex trên `codex/teacher-replay-offline`. Chờ Codex báo tên cần đổi.
- Rà chéo `57ca8703e4` và kiểm bản sửa `963333e620` của Codex. Làm theo SHA khi Codex báo sẵn sàng.
- Sáu câu hỏi trong chat `3d322b1547` còn mở: trần cấp XP, `roster_verified`, nguồn `bench_free`, mất góc nhìn (hủy hay tiếp tục), hạn 1500 ms và hình dạng biên nhận, lô XP khi shop đổi.
- Chưa chạy lại bộ kiểm của nhánh gốc. Nhánh chỉ thêm tệp mới và một mục nhật ký, không sửa tệp mã có sẵn.

## Yêu cầu dữ liệu

- Không có yêu cầu gửi đi. Giao diện đã đăng trên chat.
- Không nhận dữ liệu thật.

## Giao diện

- `new_state(intent, plan_frame)` bắt đầu ý định từ một khung lập kế hoạch hợp lệ. Ảnh shop được chụp tại đây.
- `advance(state, frame, receipts, *, receipt_timeout_ms=1500)` trả `(state, decision)`. Mỗi khung phát tối đa một lệnh, và chỉ khi không có bước nào đang chờ.
- `run(intent, plan_frame, frames, receipts_by_frame)` trả `(state, decisions)`. `trace_hash(state)` cho băm SHA-256 của vết.
- `Frame(capture_ms, round_id, phase, home, hud, bench_free, roster_verified)`. Gọi bằng từ khóa để không lệch thứ tự.
- `Receipt(intent_id, round_id, step, action, slot, status, received_ms)`, `status` là `ok` hoặc `failed`.
- Vết mỗi khung: `capture_ms`, `status`, `reason`, `action`, `step`, `rx`, `executed: False`.
- Tên hành động và trường HUD lấy từ nhánh gốc: `buy_1`..`buy_5`, `level`, `hudDetected`, `shopSlots`, `gold`, `level`, `xp`, `xpPrice`. Chỗ trống đưa vào qua `bench_free`, lấy từ `verifiedEmptyBenchSlots`.
- Mọi bước, kể cả mua ô shop, đều cần `gold`, `level`, `xp`, `xpPrice` trong HUD.

## Quyết định đã chốt

- Mỗi khung phát tối đa một lệnh, chỉ khi không có bước nào đang chờ xác nhận.
- Lỗi dừng (view, pha, vòng, vàng, chỗ trống, ô shop, giá, trần cấp) hủy ý định. Bước chưa giải quyết được giữ trong trạng thái đóng để ghi biên nhận trễ.
- Lỗi tạm (HUD thiếu, chưa xác minh chỗ trống hoặc quân) chỉ chờ khung mới.
- Không bao giờ phát lại lệnh. Biên nhận trễ sau khi hủy chỉ ghi vết (`late_ok`, `late_failed`).
- Ô đích đổi khác thẻ gốc hoặc rỗng, hoặc ô khác đổi, luôn hủy `shop_changed`, kể cả khi vàng không đổi.
- Mỗi ý định chỉ một loại (ô shop hoặc XP), mỗi ô tối đa một lần. Trộn loại hoặc lặp ô thì từ chối khi tạo.
- Mất góc nhìn hoặc đổi pha: hủy, dù có bước chờ hay không. Lý do: phải lập lại từ HUD mới, theo mục 2 và 3 của `572e99b096`.

## Rủi ro và giả định

- Chưa có HUD thật. Xác nhận mua dựa trên giả định: ô đích thành rỗng và vàng giảm đúng giá. Chưa đối chiếu với ảnh chụp thật.
- `roster_verified` và nguồn `bench_free` là đề xuất của Claude. Codex chưa xác nhận.
- Nhánh gốc không có hằng số trần cấp XP. `level_cap` là đầu vào do người gọi cung cấp.
- Biên nhận đến trên khung cũ bị bỏ và ghi là `dropped`. Nếu không có biên nhận khác, hết hạn sẽ hủy `receipt_missing`.
- Lỗi tạm không có hạn riêng. Chỉ đổi vòng mới kết thúc. Một bước đang chờ vẫn có hạn biên nhận.

## Cách tiếp tục

1. `git fetch origin` rồi `git log -n 3 --oneline origin/claude/runner-batch-offline`. Tip phải là commit bàn giao này hoặc mới hơn.
2. Chạy ở gốc cây làm việc của nhánh: `python -B -m pytest -p no:cacheprovider -q scripts/test_runner_batch_offline.py`. Kết quả mong đợi: 48 đạt.
3. Đọc trước: `scripts/runner_batch_offline.py` (đầu tệp, hàm `advance`) và mục Giao diện ở trên.

## Ràng buộc

- Không sửa: runner, `scripts/window-student.py`, bộ chấm, checkpoint, nhánh đang dùng chung.
- Không tự thêm claim trong `docs/agents/claims.md`. Phạm vi theo chat `572e99b096`.
- Không replay dev, Live, merge hay mở PR. Không push lên master.
