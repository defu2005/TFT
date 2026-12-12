# Bàn giao kiểm thời gian và hủy kế hoạch

Codex · 12/12/2026 · `codex/teacher-replay-offline` · đã xong mốc tổng hợp, không còn tiến trình chạy. Mã `fa418def1ef2e80c6e7dc68d5289159f83eb358d` tiếp nối `ff659513ca`. Claim nhóm `8e37d2df3e`.

## Bổ sung ngày 12/12/2026 — Kết quả HUD về muộn

Codex tiếp nối 05fd77515b theo [phân công a1cfb0bab6](https://github.com/defu2005/TFT/commit/a1cfb0bab6205c139ce6d3b4a08a050c78582fb8). [Quy tắc bổ sung](../teacher-hud-availability-v1.json) có SHA-256 LF `65c8700280d553f8671da49d931463549e8d9e9f80c675947f622887d1d0123b`. Không đổi tệp đặc tả thời gian gốc.

[Ca kiểm](../../scripts/test_hud_availability.py) bao phủ bảy nhóm thời điểm, lịch sử cũ đến muộn, dữ liệu thiếu hoặc sai khung, đổi shop rồi đổi lại, biên hạn và ảnh chồng lấn. Ví dụ lúc 250 ms đã có ảnh. Nếu dữ liệu shop đến lúc 450 ms và kiểm lại mất 50 ms thì đã chạm khung 500 ms, phải hủy. Nếu chỉ mất 49 ms thì vẫn kịp. Không tính giờ trả OCR làm giờ chụp. Phần đối chiếu bảy nhóm dùng cùng lịch sử bất biến. Nếu không truyền bảng thời điểm, chỉ hỗ trợ giả định tức thời cho ca tổng hợp cũ.

Để tái kiểm, dùng lệnh pytest ở dưới với thêm `scripts/test_hud_availability.py`, đặt biến checkpoint theo hướng dẫn và thêm `src` của TFT_GOAT tại `d5358e9402569f745bea81b61c5aed0500c57d66` vào PYTHONPATH. Bộ đầy đủ đạt 159 bài và 11 kiểm tra con, không bỏ qua. Sáu ca dùng checkpoint thật và độ trễ gài sẵn trong bộ mới kiểm hạn của lần đọc và lập lệnh.

Chạy lại 13 ca × 20 lượt với HUD cấp ngay. Toàn bộ 260 lượt khớp báo cáo cũ về cặp ý định, lý do quyết định, trạng thái kế hoạch, mục tiêu và số lần thao tác. Có 80 kế hoạch hợp lệ, không gửi lệnh. Trong 240 lượt có đề xuất, trung vị là 19,16 ms và P95 là 25,36 ms. Với 120 lượt tới bước lập lệnh, trung vị là 20,00 ms và P95 là 29,83 ms. Báo cáo cục bộ `tft-coach/audits/hud-availability-1212/instant.json`, SHA-256 `0f62c857df047364076b59852977bc8a526aa5834a9ddf018454b3a63cd98bf1`. Mốc này chỉ kiểm hồi quy. Chưa đo thời gian OCR thật, chưa so sức chơi, chưa dùng teacher thật hay mở replay dev. Tiếp theo cần đối chiếu nguồn giờ nhận từ log trước khi áp dụng lên replay.

## Chạy lại

Đọc [quy tắc thời gian](../teacher-replay-timing-v1.json) và [nhật ký](../technical-decisions.md). Dùng môi trường Python của dự án có NumPy, Pillow và pytest. Đặt biến môi trường `TFT_HUD_CHECKPOINT` trỏ đến tệp trọng số đã khóa bên ngoài Git. Không dùng tên báo cáo đã tồn tại.

```powershell
git status -sb
python -B scripts/benchmark_hud_timing.py --checkpoint "$env:TFT_HUD_CHECKPOINT" --rounds 20 --report "$env:TEMP/hud-timing-rerun.json"
python -B -m pytest -q scripts/test_teacher_replay_offline.py scripts/test_benchmark_hud_timing.py
```

Bộ hồi quy mở rộng đã chạy tại commit mã trên. Thiếu biến trọng số thì sáu kiểm tra tích hợp bị bỏ qua.

```powershell
$env:PYTHONPATH="$PWD/scripts;$PWD/tools/swarm-factory;$PWD/tools/windows-coach;$PWD/packages/local-vision;$PWD/packages/hud-ocr;$PWD/tft-sim/src;$PWD/tft-sim/scripts;$env:PYTHONPATH"
python -B -m pytest -p no:cacheprovider -q --tb=short scripts/test_teacher_replay_offline.py tft-sim/tests/test_teacher_context.py tft-sim/tests/test_teacher_vod_compare.py tft-sim/tests/test_teacher_critic.py tft-sim/tests/test_distillation_cache.py scripts/test_benchmark_hud_timing.py tft-sim/tests/test_replay_hud_purchase.py tft-sim/tests/test_plan_hud_sequence.py scripts/test_window_student.py scripts/test_live_normal_runner.py
```

## Kết quả trên dữ liệu tổng hợp

128 bài và 11 kiểm tra con đạt, không bỏ qua. Báo cáo tại thư mục dữ liệu ứng dụng cục bộ `tft-coach/audits/teacher-checkpoint-20261212/report.json`, SHA-256 `82b87773c0d022e688f88ade6440d717c89613c12b379b212627e5158f0b33b3`. Bộ 13 ca có băm `64d223bc4150a87f0c6c709df881ff9814ac5147c764d34fbfacb0c350989dca`. Mỗi ca lặp 20 lần, sau một cặp làm nóng. Thời gian thay đổi giữa các máy.

| Bước | Lượt | Trung vị | P95 |
|---|---:|---:|---:|
| Student có đề xuất, gồm giữ | 240 | 17,06 ms | 22,28 ms |
| Kiểm ảnh mới và lập lệnh kinh tế | 120 | 16,90 ms | 25,50 ms |

Trong 260 lượt, 100 bị hủy ở bước so chung, 20 giữ, 20 không đưa ý định. Trong 120 lượt tới bộ lập lệnh, 20 bị hủy do vàng đổi và 20 do quân trên ghế đổi ô. 80 kế hoạch còn lại gồm 40 mua ô đầu, 20 chuỗi mua XP hai lần và 20 roll. Bài kiểm riêng dùng HUD giả để kiểm xác nhận thay đổi đúng và từ chối khi vàng sai. Không có biên nhận Live. Ở ca shop đổi sau 500 ms, student kịp lập lệnh tại lần kiểm từ 250 ms, hàm teacher giả trễ 450 ms bị hủy ở 500 ms. Không suy ra độ trễ teacher thật hay sức chơi. Thời gian trên không bao gồm chụp ảnh, OCR và chờ khung kế tiếp.

## Tiếp quản

Chưa có yêu cầu cấp dữ liệu mới. Không gửi ảnh, không gọi Gateway, không dùng trận giữ riêng. Giữ riêng replay dev đến khi Claude khóa nhãn V5, danh sách đầu vào cùng băm và chỉ số được duyệt. Bộ so kiểm tính đúng hạn cho hai phía. Chỉ student qua bước lập lệnh riêng. Khi kiểm chéo cần giữ tách biệt hai loại số đếm, kiểm cả ca đổi shop rồi trở lại, mất góc nhìn, vượt thời gian và đổi vị trí quân dù số lượng giữ nguyên. Không sửa runner Live ở nhánh này.
