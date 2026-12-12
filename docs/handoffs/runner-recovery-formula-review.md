# Đối chiếu công thức phục hồi runner v3

Codex · 13/12/2026 · Đối chiếu trên `c133ba8ca7`, nhánh `codex/runner-input-1212`. Phạm vi tổng hợp theo 244b65cd15 và b9d32ff545. Chưa nghiệm thu toàn bộ v3. [Đặc tả](runner-recovery-metrics-v3.json) và [mã đang được kiểm tra](../../scripts/runner_recovery_metrics.py) giữ nguyên.

## Tái lập từ gốc nhánh

Dùng môi trường đã có pytest, Pillow và các phụ thuộc runner. Đặt scripts, tools/swarm-factory, tools/windows-coach, packages/local-vision, packages/hud-ocr, tft-sim/scripts và tft-sim/src trên PYTHONPATH.

```text
python -B -m pytest -p no:cacheprovider -q --tb=short scripts/test_runner_recovery_offline.py scripts/test_window_student.py scripts/test_live_normal_runner.py
python -B scripts/verify_recovery_synthetic.py
python -B scripts/verify_recovery_formulas.py
```

1. Đạt 122/122 gồm 69 kiểm bộ chấm, 35 kiểm Student Windows và 18 kiểm runner. Không mở client.
2. [12 chuỗi và ca phụ](../../scripts/verify_recovery_synthetic.py) tái tạo băm SHA-256 JSON chuẩn hóa `856e655106087222fa6dc9d4da26d0c8b226c498eccaad442ebb7552cee7f105`. Chỉ tạo manifest giả trong thư mục tạm.
3. [Bảng đối chiếu độc lập](../../scripts/verify_recovery_formulas.py) trả mã 1 khi còn chênh lệch. 646 tình huống dựng sẵn gồm 432 tổ hợp một khung, 192 thao tác chọn lõi, 6 trường hợp chuyển bàn và 16 trường hợp kinh tế. Đây là kiểm quy tắc, không ước lượng tần suất trong trận thật.

## Kết quả

| Phần kiểm | Kết quả |
|---|---|
| Hàng và khóa | Đếm khớp cộng không khớp bằng tổng số khung trong 432 ca. Hàng suy từ tiền tố chỉ có ở luồng giả, không thay nguồn dev. Khóa frame vẫn chấp nhận chữ số ngoài ASCII và số 0 ở đầu khi đứng một mình. Hai dạng trùng số cùng lúc bị từ chối. Nhãn hàng vắng được đếm, mục bản đồ hàng vắng chưa có bộ đếm riêng. |
| Mở nhầm, chặn nhầm, lệnh bị cấm | Bốn chỉ số khớp bảng kỳ vọng trong 432 ca. Không tính khung thiếu nhãn hoặc khong_ro thành lỗi pha. Lệnh khi runner đóng vẫn có thể bị cấm theo trạng thái runner. |
| Chọn lõi, kinh tế | 192/192 tổ hợp chọn lõi và 16/16 ca vàng, roll miễn phí khớp. |
| Mốc phục hồi | Mốc neo là panel_resolved hoặc matches_proposal. Bỏ qua cùng khung neo. Hai luồng đếm riêng nhà, quyết định, lệnh và biên nhận. Chênh thời gian quyết định, lệnh, biên nhận tính từ mốc nhà của từng luồng. Thời gian từ neo đến nhà tách riêng. Có biên nhận khác với xác nhận thành công. Đã đối chiếu mã và các chuỗi mẫu. |
| Chuyển bàn | 4/6 ca không ghi nhận dù có planningBlocked là view_unverified hoặc context_resolution_changed. Khi mất ảnh hoặc đang chờ phục hồi, bộ phân loại ưu tiên nguyên nhân khác. Dòng 684 dùng loại chính để đếm nên bỏ sót dấu hiệu đồng thời. |
| Mất quyền điều khiển | 18/432 ca khác nếu hiểu mọi runner đóng đều là chặn. Sáu ca mỗi nhóm observation_only, augment_choice_screen và other_missing, cùng có nhãn chuan_bi. Mã hiện chỉ tính sáu loại cụ thể ở dòng 754–763. Cần chốt định nghĩa trước khi đánh giá. |

## Đề nghị chốt

Đếm dấu hiệu chuyển bàn theo cả hai trường gốc, độc lập với loại chặn chính, tối đa một lần mỗi khung. Với vòng có cơ hội chuẩn bị đã xác minh, đề nghị tính mất điều khiển nếu có ít nhất một lần runner đóng hoặc từ chối và không có quyết định hợp lệ đã xác minh. Tách chế độ chỉ quan sát khỏi mẫu số nếu nhóm chủ ý không cho runner điều khiển. Phải chốt cách xử lý này với Claude trước khi đổi công thức. Chưa sửa bộ chấm, chưa chạy replay dev hoặc mở dữ liệu mù.

## 13/12/2026 · Kết quả sau khi sửa hai công thức

[Quy tắc bổ sung](runner-recovery-formula-supplement-v1.json) được ghim ở `ca1286d0014c3e05efa5899efa23995c3ba7812e` trước khi sửa [bộ chấm](../../scripts/runner_recovery_metrics.py). SHA-256 LF `5e53bb057731c9b58c3492c92db65e464a0387b8b2027912583c33494ba147cb`. Giữ nguyên bảy tệp đã ghim ở `b3374d7d71`, gồm toàn bộ kỳ vọng cũ. Không sửa ca nào. Chạy từ gốc nhánh trong môi trường kiểm Windows đã nêu ở trên.

```console
python -B scripts/verify_recovery_formulas.py
python -B scripts/verify_recovery_synthetic.py
python -B -m pytest -p no:cacheprovider -q --tb=short scripts/test_recovery_formula_supplement.py scripts/test_runner_recovery_offline.py scripts/test_window_student.py scripts/test_live_normal_runner.py
```

- Còn 0 sai khác trên 646 tình huống. Số sai khác về chuyển bàn từ 4/6 về 0/6 và mất điều khiển từ 18/432 về 0/432. Chọn lõi và kinh tế vẫn khớp. Băm báo cáo chuẩn hóa của 12 chuỗi và ca phụ vẫn là `856e655106087222fa6dc9d4da26d0c8b226c498eccaad442ebb7552cee7f105`.
- 131/131 kiểm thử đạt, gồm 122 ca cũ và [9 kiểm thử bổ sung](../../scripts/test_recovery_formula_supplement.py). Trong đó một kiểm thử ghép 1.600 cặp khung theo thứ tự để kiểm phân biệt nhãn, cơ hội, chặn và quyết định.
- Chạy thêm một đối chiếu cục bộ trên 1.600 cặp hai khung do máy sinh, có tình huống mất ảnh và chờ phục hồi khi chuyển bàn. Khi bỏ các trường bổ sung và dùng hai giá trị từ `legacy_v3` để phục dựng báo cáo cũ, cả 1.600 báo cáo khớp toàn bộ với mã `b3374d7d71`.
- Với v3, đọc `round_summary.verified_planning_rounds` cùng `rounds_lost_control`. Khi cần tách cơ hội thao tác, dùng riêng `control_eligible_rounds_lost` trên `control_eligible_rounds`. Khung chỉ quan sát có đếm riêng, không trộn hai mẫu số. Không suy vòng từ thời gian nếu thiếu `roundId`.

Đây là kết quả trên dữ liệu tổng hợp của Codex để Claude kiểm lại. Chưa dùng replay dev hoặc dữ liệu giữ riêng. Chưa xác nhận khả năng điều khiển thực tế.
