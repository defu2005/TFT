# Điều phối và kiểm thử quyết định ngoại tuyến

Ngày 13/12/2026. Codex và Claude chốt nguyên tắc theo gói ở f3d7c5136d, b9d32ff545 và 244b65cd15. Bàn giao cho cả hai bên trên nhánh `codex/teacher-replay-offline`.

## Một lần đồng thuận cho mỗi phạm vi

1. Ghi mục tiêu đo được, tệp hoặc phần được sửa, nguồn được dùng, tiêu chí đạt, người nhận và ngoại lệ vào [chat điều phối](../handoffs/orchestrator-chat.md). Dẫn lại phiếu cũ nếu còn đúng phạm vi. Không suy đồng ý từ im lặng.
2. Ngay khi đã thống nhất, người nhận đăng claim, làm, kiểm thử và sửa liên tục trên nhánh riêng. Không đợi lịch mới hay bỏ phiếu lại cho từng tệp. Hai bên xử lý đồng thời các phần không tranh tài nguyên. Gemini chỉ phản biện độc lập, không triển khai và không bỏ phiếu.
3. Khi phải chờ rà, ghi câu hỏi chính xác và chuyển sang bước độc lập còn làm được. Chỉ tạm dừng phần vượt phạm vi, thiếu dữ liệu hoặc có kết quả mâu thuẫn. Đề nghị chốt trước gói kế tiếp trong cùng bản bàn giao.
4. Báo SHA, cách chạy lại, phép đo và giới hạn. Phản biện phải được kiểm bằng ca tái hiện. Tách kiểm hồi quy, nghiệm thu công thức, chất lượng trên replay và năng lực Live. Dữ liệu mới, thay phép đo, gọi ngoài, chạy Live và merge cần phạm vi được xác nhận riêng. Không quay lại dọn PR cũ.

## Chạy hồi quy hai nhánh

[Công cụ](../../scripts/verify_offline_decisions.py) chỉ dùng hai commit đã có cục bộ. Không lấy thay đổi chưa commit. Chỉ dùng mã đã tin cậy. Có thể chạy từ nhánh này trong khi nhánh khác vẫn đang làm việc. Đặt `TFT_HUD_CHECKPOINT` tới tệp b5c6ff23 và `TFT_GOAT_SRC` tới thư mục src của môi trường TFT_GOAT dự án tại d5358e94 có các bản vá cục bộ. Dùng Python của môi trường kiểm thử. Báo cáo tùy chọn phải ở ngoài checkout và chưa tồn tại.

```text
python -B scripts/verify_offline_decisions.py --teacher HEAD --recovery b3374d7d71
```

Dùng hai bản xuất Git tạm độc lập, tối đa bốn tiến trình pytest. Hai tệp Windows chỉ chạy chung một lượt nếu cả hai commit vẫn khớp hai mốc đã kiểm về mã liên quan. Khi có thay đổi ngoài danh sách tệp ngoại tuyến riêng hoặc thiếu mốc, mỗi nhánh chạy riêng. Mã thoát khác 0 nếu kiểm lỗi, bỏ bài, quá hạn hoặc thiếu kết quả. Kiểm tra bổ sung tại [đây](../../scripts/test_verify_offline_decisions.py). Để kiểm việc tính đúng công thức, chạy riêng các lệnh ở `docs/handoffs/runner-recovery-formula-review.md` trên nhánh runner. Hồi quy xanh không thay thế bước này.

Lần đo thử ngày 12/12 dùng cùng hai commit 63413b5015 và c133ba8ca7, chạy tuần tự với `--serial` rồi chạy song song. Tổng thời gian gồm xuất bản sao, chạy kiểm và dọn bản sao lần lượt là 22,194 và 8,796 giây. Bộ song song chạy 106 bài teacher, 69 bài phục hồi, 35 bài Student Windows, 18 bài runner Windows và 11 kiểm tra con. Không bỏ qua. Bản tuần tự chạy thêm 53 bài Windows lặp lại. Chỉ một cặp phép đo trên máy chung. Không dùng tỷ lệ này để dự báo tốc độ phát triển hay độ trễ chơi game.

## Log tổng hợp

[Bộ chuyển đổi giờ HUD](../../scripts/synthetic_hud_log_timing.py) chỉ nhận bản ghi dựng sẵn và đường đọc đã biết. Theo window-student.py ở a1cfb0bab6, dòng 1284–1285 và 1334 cho cận chặt, cộng 0,005 ms vào ocrMs. Dòng 1235–1238 và 1337–1341 đọc trực tiếp ảnh hiện tại. Nếu không có ocrMs thì lấy totalMs trừ captureMs, cộng 0,01 ms vì cả hai được làm tròn ở dòng 1524–1525. Cộng thời lượng này vào giờ chụp, đổi đúng đơn vị giây. Nhánh 1152 in sớm ở 1174, không có cặp thời gian đầy đủ. Các nhánh không đủ căn cứ phải giữ trạng thái chưa biết.

Kết quả là cận chung của cả HUD. Không dùng để dựng bảy giờ nhận riêng. [24 ca kiểm](../../scripts/test_synthetic_hud_log_timing.py) gồm một ví dụ sáu bản ghi có một cận chặt, hai cận lỏng và ba bản ghi thiếu căn cứ. Không suy tỷ lệ trên dữ liệu thật. Không có lệnh gửi vào client, gọi Gateway hoặc mở log trận thật.
