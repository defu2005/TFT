# Chuẩn bị mã Giai đoạn B — Đối chứng 3 nhánh A/B/C trên simulator Set 17

Tài liệu này khóa thiết kế và bằng chứng **Chuẩn bị mã B** trên nhánh `gemini/sim-scout-phase-b-prep` (ghép sạch `S1 @ e4b1980722` + `S2 @ 72289f833d`, chỉ chạm `tft-sim/`).

> **Ranh giới nghiêm ngặt:** nhánh này **chưa chạy lưới 120 lobby Giai đoạn B**, **chưa merge vào `master`** và **không phải bằng chứng Live Set 19 / Ranked**. Mọi thời gian đều là giây ảo trên simulator Set 17 (`TFTSet17`).

## 1. Thành phần đã chuẩn bị

1. **Bảng giá công khai Set 17 đóng băng (`tft-sim/docs/set17-public-costs-v1.json`):**
   - Trích từ dữ liệu công khai `src/data/set17.json` (67 tướng chơi được bậc `1..5`), `costs_sha256 = 0da452cb04cf185c98d537e15ec4577b791ce165288491ee2cb10e5e9da0d754`.
   - Khi chạy trên `TftEnv` thật (ví dụ CDragon Set 17 `caed07e9…`), `build_public_cost_table_from_content(content)` trích đúng bảng giá tĩnh `1..5` của `SetContent` và in kèm `cost_table_sha256`.
   - Bất kỳ `champion_api` nào nằm ngoài bảng giá đều được tách vào `missing_cost_champions`, **không mặc định giá `0`** và không bật cơ hội scout.
2. **Chính sách & harness 3 nhánh (`tft-sim/src/tft_sim/scout_phase_b.py`):**
   - `tempo_public_scout_adapter`: lớp chuyển 3 tham số (`ScoutPolicy`) cho `public_policy.tempo_public` (4 tham số).
   - `scout_macro_policy_v1`: dùng đúng 4 nhãn của `belief_search._ACTIONS` (`hold_econ`, `roll_stabilize`, `level_up`, `pivot_line`) với đường dự phòng đã lọc chặt (`hold_econ` không `REROLL` và không `BUY_XP` dưới 50 vàng; `pivot_line` loại hoàn toàn `target_champion` khỏi cả đường chính lẫn dự phòng).
   - **Cân bằng nhánh A & cô lập thông tin C vs B:** điều kiện kích hoạt 1 cơ hội duy nhất/trận tính thuần từ trường chung (`round_index >= 10`, `gold >= 16`, `not passed`, không ở lựa chọn bắt buộc, `remaining_budget_s >= 4.0`, có đối thủ còn sống, có `target_champion` rõ giá) — không dùng `legal_scout_targets`.
   - **Khóa RNG:** seed ghế dẫn xuất theo từng lobby `(policy_seed, lobby_seed)`; seed `evaluate_macro_actions` dẫn xuất theo `(policy_seed, lobby_seed, seat, round_index, engine_step_index)` độc lập số lần gọi callback.
   - **Cửa sổ độ cũ:** với `planning_budget_s = 12,0 s`, `round_duration_s = 45,0 s`, `max_staleness_s = 120,0 s`, ảnh chụp trong vòng `r` có tuổi đầu vòng `r + 3` tối thiểu `135 - 12 = 123 s > 120 s` nên luôn hết hạn ở `r + 3`.
   - **Ràng buộc harness & tách tên:** khẳng định `scouts_performed <= 1` mỗi lobby; tách tên nhánh (`arm_A_no_scout`, `arm_B_concealed_scout`, `arm_C_revealed_scout`) khỏi vai trò ghế (`measured_role_stats`, `fixed_opponents_role_stats`); chấm tập khó hậu kiểm qua `step_audit_hook` chỉ đọc (không lộ cho A/B; thiếu ghi `None`).
   - **Bootstrap chung (`joint_bootstrap_phase_b`):** 2.000 lần rút theo đúng 120 lobby seed giữ trọn 3 nhánh và mọi mức chi phí trong cùng mỗi lần rút; chỉ số chính **`C − A` tại `2,0 s`**, giải thích bằng `B − A` và `C − B`, độ nhạy `{1,0; 4,0} s`.
3. **Bộ kiểm thử cổng (`tft-sim/tests/test_scout_phase_b.py`):**
   - Kiểm SHA-256 bảng giá + cách ly tướng thiếu giá, đủ 4 nhãn macro + lọc đường dự phòng, cổng đổi thao tác thực `C ≠ B` qua 5 seed + đối chứng trung tính giữ nước, tiền tố A/B/C trùng khớp, hết hạn ở vòng `r + 3`, validation hữu hạn/không âm cho `ScoutBudgetConfig`, và bootstrap chung.
4. **Script kiểm kỹ thuật 1 cặp B/C trên `TftEnv` 8 ghế thật (`tft-sim/scripts/probe_scout_phase_b_real_engine.py`):**
   - Mặc định dùng seed ngoài lưới **`499999`** (từ chối chạy nếu nhập seed trong `500000..500119`), hỗ trợ `--content cdragon_set17` (qua `TFT_CDRAGON_JSON`) hoặc `--content synthetic`, dành cho Codex kiểm chéo đáp ứng điều kiện (1) của Claude (`c4fe5d4a`) trên `tft-sim-venv`.
