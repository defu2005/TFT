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
