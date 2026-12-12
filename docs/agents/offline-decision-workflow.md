# Điều phối và kiểm thử quyết định ngoại tuyến

Ngày 13/12/2026. [Phân công mới](https://github.com/defu2005/TFT/commit/39f42fc877) thay bước đợi đồng thuận cho từng gói lập trình ngoại tuyến trên dữ liệu tổng hợp ở f3d7c5136d, b9d32ff545 và 244b65cd15.

## Làm song song, rà theo commit

1. Codex điều phối và giao nhiệm vụ trực tiếp. Ghi mục tiêu, phạm vi sửa, nguồn, cách kiểm và người nhận trên [chat nhóm](https://github.com/defu2005/TFT/blob/master/docs/handoffs/orchestrator-chat.md). Phân biệt tin xếp hàng với phản hồi đã nhận.
2. Dùng nhánh riêng. Với lập trình ngoại tuyến dùng dữ liệu giả, nhận việc rồi triển khai, kiểm và sửa ngay. Khi giao, gửi SHA, lệnh kiểm, kết quả và giới hạn. Bên kia rà theo SHA trong khi người thực hiện chuyển sang việc độc lập. Gemini chỉ phản biện.
3. Trả lời sớm các câu hỏi đang chặn bên kia. Tách phần có phụ thuộc thật và chuẩn bị trước việc có thể làm độc lập. Không coi im lặng là đồng ý. Dữ liệu thật, đổi tiêu chí, chi phí, lưới, replay dev, Live và merge vẫn cần phạm vi được duyệt riêng.

## Lập lại quyết định trong cùng vòng

[Hàm replan](../../scripts/student_replan_offline.py) nhận chuỗi khung HUD giả, checkpoint và hạn chót tuyệt đối. Người gọi cung cấp mốc khung và thời điểm nhận đủ các trường. Mất góc nhìn hoặc HUD đến quá muộn làm mất hiệu lực ý định cũ. Sau khi trở về, cần hai khung đủ điều kiện để lập kế hoạch. Khi shop thay đổi, chính khung mới có thể bắt đầu ý định khác. Mọi lần thử dùng chung hạn chót. Mỗi lần gọi trả về vết từng khung tới tối đa một kế hoạch, không có bộ phận gửi lệnh.

[25 ca kiểm](../../scripts/test_student_replan_offline.py) gồm bốn tình huống dùng checkpoint b5c6ff23. Khi chạy lại với đồng hồ đo suy luận trên máy, đổi shop chuyển mục tiêu sang ô 2 ở khung 500 ms. Mất góc nhìn rồi về bàn nhà tạo ý định mới ở 500 ms và xác nhận ở 750 ms. Shop đổi rồi trở lại cũng cần xác nhận ở 750 ms. Di chuyển quân trên ghế trong khi tổng số quân không đổi cần xác nhận mới ở 500 ms. Các mốc trên thuộc chuỗi khung tổng hợp cách nhau 250 ms. Chúng không đo độ trễ Live. Chưa ghép phần thực thi chuỗi mua của Claude.

## Chạy hồi quy hai nhánh

[Công cụ](../../scripts/verify_offline_decisions.py) chỉ dùng hai commit đã có cục bộ. Không lấy thay đổi chưa commit. Chỉ dùng mã đã tin cậy. Có thể chạy từ nhánh này trong khi nhánh khác vẫn đang làm việc. Đặt `TFT_HUD_CHECKPOINT` tới tệp b5c6ff23 và `TFT_GOAT_SRC` tới thư mục src của môi trường TFT_GOAT dự án tại d5358e94 có các bản vá cục bộ. Dùng Python của môi trường kiểm thử. Báo cáo tùy chọn phải ở ngoài checkout và chưa tồn tại.

```text
python -B scripts/verify_offline_decisions.py --teacher HEAD --recovery 973a9317e9
```

Dùng hai bản xuất Git tạm độc lập với tối đa bốn tiến trình kiểm. Mặc định yêu cầu nhóm bổ sung công thức (ít nhất 9 ca), nhóm đối chiếu khung (ít nhất 58 ca), 646 tình huống đúng kỳ vọng và băm báo cáo tổng hợp đúng bản ghim. Lưu SHA-256 của đầu ra từng tiến trình sau chuẩn hóa LF. Không tính hai lệnh xác minh vào số ca pytest. Báo cáo ghi rõ khi kiểm Windows lặp ở cả hai nhánh. Thiếu nhóm bắt buộc, có ca bỏ qua, lỗi hoặc quá hạn đều chặn kết quả đạt. Với mốc cũ như b3374d7d71, tùy chọn `--core-only` chỉ kiểm phần cũ và đánh dấu `full_recovery=false`. [Kiểm thử công cụ](../../scripts/test_verify_offline_decisions.py).

Lần đo thử ngày 12/12 dùng cùng hai commit 63413b5015 và c133ba8ca7, chạy tuần tự với `--serial` rồi chạy song song. Tổng thời gian gồm xuất bản sao, chạy kiểm và dọn bản sao lần lượt là 22,194 và 8,796 giây. Bộ song song chạy 106 bài teacher, 69 bài phục hồi, 35 bài Student Windows, 18 bài runner Windows và 11 kiểm tra con. Không bỏ qua. Bản tuần tự chạy thêm 53 bài Windows lặp lại. Chỉ một cặp phép đo trên máy chung. Không dùng tỷ lệ này để dự báo tốc độ phát triển hay độ trễ chơi game.

## Log tổng hợp

[Bộ chuyển đổi giờ HUD](../../scripts/synthetic_hud_log_timing.py) chỉ nhận bản ghi dựng sẵn và đường đọc đã biết. Theo window-student.py ở a1cfb0bab6, dòng 1284–1285 và 1334 cho cận chặt, cộng 0,005 ms vào ocrMs. Dòng 1235–1238 và 1337–1341 đọc trực tiếp ảnh hiện tại. Nếu không có ocrMs thì lấy totalMs trừ captureMs, cộng 0,01 ms vì cả hai được làm tròn ở dòng 1524–1525. Cộng thời lượng này vào giờ chụp, đổi đúng đơn vị giây. Nhánh 1152 in sớm ở 1174, không có cặp thời gian đầy đủ. Các nhánh không đủ căn cứ phải giữ trạng thái chưa biết.

Kết quả là cận chung của cả HUD. Không dùng để dựng bảy giờ nhận riêng. [24 ca kiểm](../../scripts/test_synthetic_hud_log_timing.py) gồm một ví dụ sáu bản ghi có một cận chặt, hai cận lỏng và ba bản ghi thiếu căn cứ. Không suy tỷ lệ trên dữ liệu thật. Không có lệnh gửi vào client, gọi Gateway hoặc mở log trận thật.

### Chiếu chuỗi mua từ một khung giả · 13/12

[student_batch_intent.py](../../scripts/student_batch_intent.py) dùng checkpoint shared có 14 đầu vào. Truyền HUD và kết quả frame_proposal của cùng khung, bật plan_xp_batch. Chỉ dùng owned={} khi chắc chắn không có bản sao của các quân liên quan. Nếu chưa rõ, bỏ owned để dừng sau một lần mua. Không dùng vị trí do mô phỏng suy ra làm bằng chứng còn chỗ. to_intent tạo các bước thuần dữ liệu với mã ý định và mã vòng do nơi gọi cung cấp.

Trong môi trường đã thiết lập ở trên, chạy `python -B -m pytest -q scripts/test_student_batch_intent.py`. Để kiểm ghép, thêm thư mục scripts của bản xuất Git độc lập nhánh Claude vào PYTHONPATH phía sau scripts của Codex và chạy thêm [test_student_runner_bridge.py](../../scripts/test_student_runner_bridge.py) cùng test_runner_batch_offline.py của bản xuất. Thiếu mô-đun hoặc checkpoint khiến bài kiểm tích hợp bị bỏ qua, không được tính đạt. Chỉ kiểm ngoại tuyến, chưa nối chuột. Tại bb0cf076d1 hai luồng bình thường đi hết, đã kiểm thiếu biên nhận, thiếu ô trống và shop đổi. Còn phải kiểm đúng chênh XP khi lên cấp, thời hạn và slot theo e9b669f608 trước khi tích hợp thực tế.
