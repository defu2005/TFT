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
- Hỗ trợ chuyển trực tiếp sang `ConfiguredOpponentTracker` (`obs.to_opponent_tracker()`, kế thừa `OpponentTracker`) chỉ từ `public_lobby` + `scouted_boards`, tự động truyền mặc định `ScoutBudgetConfig.max_staleness_s` (giây, mặc định `120.0`, biên đóng `age <= max_staleness_s` còn mới và chỉ `age > max_staleness_s` quá hạn — khớp quy ước S1/S2) xuống mọi truy vấn `get_contested_counts` và `summarize_lobby_pressure`, giữ nguyên ảnh cũ kèm `scouted_at_s` và quy ước `unknown != 0`.
- Hàm `_extract_traits` tra cứu trực tiếp `state.set_content.champions[unit.champion_api].traits` để báo lỗi ngay khi thiếu tướng hoặc `set_content`, tránh trả tộc-hệ rỗng âm thầm.

### 1.2. Ngân sách thời gian từng ghế, chế độ nhánh B & cơ chế đi/về không gửi `PASS` sớm
- `ScoutBudgetConfig` định nghĩa ngân sách chuẩn bị mỗi vòng (`planning_budget_s`), chi phí thao tác chuẩn bị (`engine_action_cost_s`, có thể đặt riêng theo loại hành động), chi phí đi xem bàn đối thủ (`scout_go_cost_s`), chi phí quay lại bàn mình (`scout_return_cost_s`), giới hạn tùy chọn số lần scout mỗi vòng (`max_scouts_per_round`) và cờ nhánh B `conceal_scout_snapshots`.
- **Giới hạn đồng hồ ảo:** đồng hồ chuẩn bị là thời gian ảo riêng từng ghế; engine `TftEnv` không chờ trong lúc ghế đi scout, nên mọi chỉ số thời gian và cơ hội bị bỏ lỡ là đơn vị giây ảo trên Set 17.
- Khi policy trả `ScoutRequest(target_seat)`:
  - Lớp bọc **không** gửi `PASS` (`0`) xuống `TftEnv` (tránh kết thúc sớm lượt chuẩn bị của ghế đó).
  - Đồng hồ ghế tăng thêm `scout_go_cost_s`, chụp ảnh đóng băng bàn/bench/tộc-hệ của riêng `target_seat` tại mốc `inspect_t` (hoặc **che ảnh mới** khi `conceal_scout_snapshots=True` mà vẫn giữ nguyên mọi ảnh chụp cũ trước đó và tăng `concealed_scouts_performed`), sau đó tăng thêm `scout_return_cost_s` và trừ tổng `scout_go_cost_s + scout_return_cost_s` khỏi `remaining_budget_s`.
  - Cờ `conceal_scout_snapshots` **không** xuất hiện trong `ScoutObservation`, nên policy ở nhánh B và nhánh C nhận cùng cấu trúc quan sát và chọn `target_seat` trước khi mở ảnh.
  - Policy được gọi lại ngay trong cùng bước chuẩn bị với `ScoutObservation` đã cập nhật ảnh chụp mới (nếu không che) và ngân sách còn lại.
- Khi `remaining_budget_s` không còn đủ:
  - Chặn toàn phần (`legal_engine_actions == (0,)`): ghi nhận `budget_blocked_steps` và `budget_blocked_candidates`.
  - Chặn một phần (chi phí theo loại hành động chặn một số ứng viên đắt hơn trong khi ứng viên rẻ hơn vẫn hợp lệ): ghi nhận riêng `partial_budget_blocked_steps` và `partial_budget_blocked_candidates`.
- Các lựa chọn bắt buộc của engine (`PICK_AUGMENT`, `PICK_GOD`, `REROLL_AUGMENT`) dùng `forced_choice_cost_s` (mặc định `0.0`) để không làm kẹt vòng lặp engine; cần nêu rõ giả định này trong bản khai báo Giai đoạn B.
- Khi mask của engine từ chối một ứng viên công khai, lớp bọc ghi nhận vào `rejected_actions` và trả `PASS` (kế thừa từ `factory_bridge`); `ScoutLobbyResult.group_summary()` tổng hợp sẵn số lượng và danh sách `rejected_actions` cùng các bộ đếm ngân sách theo từng nhóm A/B.

## 2. Ba bài kiểm thử tiền đề (`tft-sim/tests/test_scout_env.py`)

1. **Tiền đề 1 (`test_precondition_1_no_opponent_identity_or_env_leak_before_scouting`):**
   - Kiểm tra trực tiếp trên **đúng đối tượng `ScoutObservation` truyền vào callback của policy**: bất biến khi đổi toàn bộ danh tính tướng của đối thủ chưa scout; duyệt đệ quy toàn bộ đồ thị đối tượng xác nhận không có tham chiếu tới `env`/`env._state` và không có bất kỳ chuỗi danh tính tướng/tộc-hệ nào của đối thủ chưa scout.
2. **Tiền đề 2 (`test_precondition_2_scouting_reveals_only_chosen_opponent_frozen_snapshot`):**
   - Khi `player_0` gửi `ScoutRequest("player_1")`: chỉ lộ đúng ảnh chụp đóng băng của `player_1` tại thời điểm `scouted_at_s` (tích hợp khớp với `OpponentTracker`), `player_2` vẫn ẩn hoàn toàn, không gửi `PASS` sớm xuống engine, và khi `player_1` đổi bài ở bước sau mà chưa scout lại thì ảnh chụp vẫn giữ nguyên trạng thái cũ kèm độ cũ tăng dần.
3. **Tiền đề 3 (`test_precondition_3_exhausting_budget_on_scouting_genuinely_misses_actions`):**
   - So cặp cùng seed, cùng shop/vàng và cùng `planning_budget_s = 4,0 s` (mỗi lần mua tốn `1,0 s`): bản tắt scout mua đủ **3/3** tướng và chủ động `PASS` khi còn `1,0 s` (`budget_blocked_steps = 0`); bản bật scout với chi phí đi+về `2,0 s` chỉ còn đủ thời gian mua **2/3** tướng (bỏ lỡ `ShopUnitC`, `budget_blocked_steps = 1`), và tăng chi phí đi+về lên `3,0 s` giảm tiếp xuống **1/3** tướng (bỏ lỡ `ShopUnitB` và `ShopUnitC`).
4. **Kiểm đóng lỗi, độ cũ `max_staleness_s`, tra cứu chặt, chặn một phần & tổng hợp theo nhóm:**
   - `test_illegal_scout_requests_fail_closed`, `test_budget_resets_across_rounds_and_tracks_cross_round_staleness`, `test_seat_scouting_snapshots_and_callables_are_isolated_across_seats`.
   - `test_config_max_staleness_s_propagates_to_tracker_for_10s_old_snapshot`: ảnh 10 giây tuổi hết hạn ở ngưỡng `5,0 s` và còn mới ở ngưỡng `20,0 s` trên cả `get_contested_counts` và `summarize_lobby_pressure`.
   - `test_max_staleness_s_inclusive_boundary_and_validation`: ảnh đúng biên `age == 10,0 s == max_staleness_s` vẫn còn mới, `age > max_staleness_s` (`9,999 s`) bị loại, và các ngưỡng/giới hạn không hợp lệ (`bool`, âm, `NaN`, `inf`, `0`) đều báo lỗi `ValueError`.
   - `test_extract_traits_fails_loudly_on_unknown_board_champion`: ném `KeyError` khi gặp tướng chưa có trong `set_content.champions`.
   - `test_partial_budget_blocking_and_rejected_actions_reported_by_group`: kiểm tra chặn một phần theo loại hành động và tổng hợp `rejected_actions` theo nhóm trong `group_summary()`.
5. **Đối chứng 3 nhánh A/B/C & chế độ nhánh B che ảnh (`test_branch_b_concealed_scout_spends_time_preserves_prior_snapshot_and_hides_flag`, `test_three_arm_abc_paired_control_action_switch_and_neutral_hold`):**
   - Nhánh B (`conceal_scout_snapshots=True`, `max_scouts_per_round=1`) tiêu tốn đúng thời gian đi+về, không tiết lộ ảnh mới, giữ nguyên ảnh chụp đã có từ trước và không làm rò cờ che ảnh vào `ScoutObservation`.
   - So cặp A/B/C trên cùng thế xuất phát/seed/ngân sách với một lượt scout định trước: (a) khi đối thủ tranh bài (`ShopUnitA` 2 sao), nhánh C đổi nước mua đầu từ `buy_1` sang `buy_2` so với nhánh B ở cùng thời gian còn lại (tách lợi ích thông tin `C − B` khỏi chi phí thời gian `B − A`); (b) ở ca đối chứng trung tính (đối thủ cầm tướng không liên quan), nhánh C giữ nguyên y hệt chuỗi hành động của nhánh B.

## 3. Điều kiện trước khi mở Giai đoạn B

Theo thỏa thuận ba bên, **Giai đoạn B chưa được triển khai trong nhánh này** và chỉ mở sau khi nhóm chốt bản khai báo trước gồm:
1. Chính sách đo cụ thể có sử dụng thông tin đã scout, kèm một bài test chứng minh hành động của chính sách thực sự thay đổi sau khi nhận kết quả scout.
2. Số cặp lobby, tập chỉ số báo cáo (chênh lệch hạng, tỉ lệ hạng 7–8 ở thế khó, số cơ hội thao tác bị bỏ lỡ, CI 95% theo lobby) và lưới chi phí thời gian scout giả định trên Set 17.
