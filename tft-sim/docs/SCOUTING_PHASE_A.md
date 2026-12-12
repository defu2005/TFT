# Scouting trong `tft-sim` — Giai đoạn A (Lớp bọc quan sát một phần & ngân sách thời gian)

Tài liệu này mô tả phạm vi và bằng chứng kiểm thử của **Việc 3 bước 2 — Giai đoạn A** trên nhánh `gemini/sim-scout-phase-a` (chỉ chạm `tft-sim/`).

> **Phạm vi bằng chứng:** đây là hạ tầng mô phỏng cho **simulator Set 17 (`TFTSet17`)**. Tài liệu này **không** chạy Giai đoạn B (so hạng theo cặp và lưới chi phí giả định) và **không** đo thời gian scout trên client TFT Live Set 19.

## 1. Thiết kế lớp bọc (`tft-sim/src/tft_sim/scout_env.py`)

### 1.1. Ranh giới thông tin tuyệt đối cho hàm policy được đo
- Hàm policy được đo có chữ ký:
  `policy(obs: ScoutObservation, memory: dict, rng: Random) -> int | ScoutRequest`
- Policy **không bao giờ nhận `env`, `env._state`, `raw_obs` hay `mask`**.
- `ScoutObservation` là dataclass đóng băng (`frozen=True, slots=True`), tách rõ 3 khối dữ liệu:
  1. `self_obs`: `Observation` cục bộ của chính ghế đang xét (dùng trực tiếp `tft_sim.public_policy.observe`).
  2. `public_lobby`: tuple các `PublicLobbyPlayer` chỉ gồm thông tin công khai trên bảng xếp hạng (`seat`, `hp`, `level`, `board_unit_count`, `eliminated`, `is_self`) — **không chứa danh tính tướng, bench, shop hay tộc/hệ đối thủ**.
  3. `scouted_boards`: tuple các `ScoutedBoardSnapshot` chỉ chứa bàn/bench/tộc-hệ đã đóng băng của **đúng những đối thủ mà chính ghế này đã chủ động gửi `ScoutRequest`**, kèm `scouted_round` và `scouted_at_s`.
- Hỗ trợ chuyển trực tiếp sang `OpponentTracker` (`obs.to_opponent_tracker()`) chỉ từ `public_lobby` + `scouted_boards`, giữ nguyên quy ước độ cũ (`max_staleness_s`) và `unknown != 0`.

### 1.2. Ngân sách thời gian từng ghế & cơ chế đi/về không gửi `PASS` sớm
- `ScoutBudgetConfig` định nghĩa ngân sách chuẩn bị mỗi vòng (`planning_budget_s`), chi phí thao tác chuẩn bị (`engine_action_cost_s`, có thể đặt riêng theo loại hành động), chi phí đi xem bàn đối thủ (`scout_go_cost_s`) và chi phí quay lại bàn mình (`scout_return_cost_s`).
- Khi policy trả `ScoutRequest(target_seat)`:
  - Lớp bọc **không** gửi `PASS` (`0`) xuống `TftEnv` (tránh kết thúc sớm lượt chuẩn bị của ghế đó).
  - Đồng hồ ghế tăng thêm `scout_go_cost_s`, chụp ảnh đóng băng bàn/bench/tộc-hệ của riêng `target_seat` tại mốc `inspect_t`, sau đó tăng thêm `scout_return_cost_s` và trừ tổng `scout_go_cost_s + scout_return_cost_s` khỏi `remaining_budget_s`.
  - Policy được gọi lại ngay trong cùng bước chuẩn bị với `ScoutObservation` đã cập nhật ảnh chụp mới và ngân sách còn lại.
- Khi `remaining_budget_s` không còn đủ cho các thao tác chuẩn bị khác `PASS`, `legal_engine_actions` chỉ còn `(0,)` (`PASS`) và bộ đếm ghi nhận `budget_blocked_steps` cùng `budget_blocked_candidates` (số ứng viên chuẩn bị vốn hợp lệ ở `public_policy.candidates(self_obs)` nhưng bị chặn do cạn ngân sách thời gian).
- Các lựa chọn bắt buộc của engine (`PICK_AUGMENT`, `PICK_GOD`, `REROLL_AUGMENT`) dùng `forced_choice_cost_s` (mặc định `0.0`) để không làm kẹt vòng lặp engine.

## 2. Ba bài kiểm thử tiền đề (`tft-sim/tests/test_scout_env.py`)

1. **Tiền đề 1 (`test_precondition_1_no_opponent_identity_or_env_leak_before_scouting`):**
   - Kiểm tra trực tiếp trên **đúng đối tượng `ScoutObservation` truyền vào callback của policy**: bất biến khi đổi toàn bộ danh tính tướng của đối thủ chưa scout; duyệt đệ quy toàn bộ đồ thị đối tượng xác nhận không có tham chiếu tới `env`/`env._state` và không có bất kỳ chuỗi danh tính tướng/tộc-hệ nào của đối thủ chưa scout.
2. **Tiền đề 2 (`test_precondition_2_scouting_reveals_only_chosen_opponent_frozen_snapshot`):**
   - Khi `player_0` gửi `ScoutRequest("player_1")`: chỉ lộ đúng ảnh chụp đóng băng của `player_1` tại thời điểm `scouted_at_s` (tích hợp khớp với `OpponentTracker`), `player_2` vẫn ẩn hoàn toàn, không gửi `PASS` sớm xuống engine, và khi `player_1` đổi bài ở bước sau mà chưa scout lại thì ảnh chụp vẫn giữ nguyên trạng thái cũ kèm độ cũ tăng dần.
3. **Tiền đề 3 (`test_precondition_3_exhausting_budget_on_scouting_genuinely_misses_actions`):**
   - So cặp cùng seed, cùng shop/vàng và cùng `planning_budget_s = 4,0 s` (mỗi lần mua tốn `1,0 s`): bản tắt scout mua đủ **3/3** tướng và chủ động `PASS` khi còn `1,0 s` (`budget_blocked_steps = 0`); bản bật scout với chi phí đi+về `2,0 s` chỉ còn đủ thời gian mua **2/3** tướng (bỏ lỡ `ShopUnitC`, `budget_blocked_steps = 1`), và tăng chi phí đi+về lên `3,0 s` giảm tiếp xuống **1/3** tướng (bỏ lỡ `ShopUnitB` và `ShopUnitC`).
4. **Kiểm đóng lỗi, qua vòng & cô lập ghế (`test_illegal_scout_requests_fail_closed`, `test_budget_resets_across_rounds_and_tracks_cross_round_staleness`, `test_seat_scouting_snapshots_and_callables_are_isolated_across_seats`):**
   - Từ chối (raise `ValueError`) khi scout lúc bị tắt, tự scout mình, vượt ngân sách hoặc dùng chung callable giữa các ghế; nạp lại `planning_budget_s` khi sang vòng mới và tăng `staleness_s` chính xác qua vòng; ảnh chụp scout của ghế A không bao giờ rò sang ghế B.

## 3. Điều kiện trước khi mở Giai đoạn B

Theo thỏa thuận ba bên, **Giai đoạn B chưa được triển khai trong nhánh này** và chỉ mở sau khi nhóm chốt bản khai báo trước gồm:
1. Chính sách đo cụ thể có sử dụng thông tin đã scout, kèm một bài test chứng minh hành động của chính sách thực sự thay đổi sau khi nhận kết quả scout.
2. Số cặp lobby, tập chỉ số báo cáo (chênh lệch hạng, tỉ lệ hạng 7–8 ở thế khó, số cơ hội thao tác bị bỏ lỡ, CI 95% theo lobby) và lưới chi phí thời gian scout giả định trên Set 17.
