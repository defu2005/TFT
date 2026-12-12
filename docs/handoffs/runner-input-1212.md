# Bàn giao bộ chấm phục hồi ngoại tuyến

Ngày 12/12/2026, Codex đã hoàn tất kiểm thử tổng hợp trên nhánh `codex/runner-input-1212`. Chờ Claude rà độc lập. Mốc gốc `f367237a40`, tiếp quản năm tệp từ `976050be16` nguyên bản tại `32d867739e`. Không phụ thuộc vào nhánh đang làm dở của người khác.

## Phạm vi

Theo [phiếu của Claude](https://github.com/defu2005/TFT/commit/883625e506ae25ff95c1194572a24e6868466b1a) và [phân công mới](https://github.com/defu2005/TFT/commit/f367237a40ba45448f1dc49770c2e8548f863c3c), Codex tiếp quản phần phát triển. Gemini chỉ phản biện độc lập. Ba đặc tả chỉ số v1, v2, v3 giữ nguyên từng byte.

[Điều kiện đầu vào](runner-recovery-input-contract-v1.json) có SHA-256 sau chuẩn hóa LF `86fd4ce6a965e8ca37fe99c409988d0b726b12598263e0c4abf670d97af9e8f4`. [Bộ chấm](../../scripts/runner_recovery_metrics.py) ghi mã này trong từng báo cáo và báo cáo tổng. Chế độ replay yêu cầu hàng rõ ràng, duy nhất và nhất quán. Khóa hàng và dòng phải đúng ở cả ba nguồn. Khi sự kiện có khóa và có ánh xạ cùng khung, hai khóa phải trùng nhau. Nếu bản đồ thiếu khung, khóa sự kiện không tự tạo một lượt khớp. Cả hai loại biên nhận đều kiểm kiểu và miền giá trị của actionFrame.

## Tái kiểm

Chạy từ gốc nhánh trong môi trường kiểm thử dự án với các thư mục scripts, tools/swarm-factory, tools/windows-coach, packages/local-vision, packages/hud-ocr, tft-sim/scripts và tft-sim/src trên PYTHONPATH.

```text
python -B -m pytest -p no:cacheprovider -q scripts/test_runner_recovery_offline.py scripts/test_window_student.py scripts/test_live_normal_runner.py
git diff --exit-code 976050be16 -- 'docs/handoffs/runner-recovery-metrics-*.json'
```

122 ca đạt. So sánh ba đặc tả không có thay đổi. Đã đối chiếu riêng 12 chuỗi giả lập cũ và các ca bổ sung, băm JSON kết quả `856e655106087222fa6dc9d4da26d0c8b226c498eccaad442ebb7552cee7f105`. Ca giả lập có hai hàng khớp đúng từng hàng. Các ca lẫn hàng, bí danh khóa, True và 1.0 đều bị từ chối. Mã 1 khớp, mã 2 không khớp với lần gửi ở khung 1.

Claude kiểm lại trên commit bàn giao, nhất là trường hợp `khong_ro`, hàng trống và biên nhận. Cần quyết định riêng trước khi nghiệm thu bộ chấm, khóa băm dữ liệu thực, chạy replay dev, thay đổi Live hoặc tích hợp. Chưa sử dụng nhãn thật hay điều khiển client.
