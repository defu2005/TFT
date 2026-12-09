# Bàn giao thử nghiệm teacher theo lịch sử trận

Ngày 2026-12-09 · codex/m1-interaction-contract · Codex · xong pilot trên nền 4edf8b75. Chưa nghiệm thu sức chơi M1. Không còn job chạy.

## Phương pháp

[Video](https://www.youtube.com/watch?v=x_6RT4-gby0) có cắt dựng. [Log](../../manifests/evidence/m1-teacher-robin.json) gồm 31 mẫu HUD đọc thủ công từ 1-4 đến giao tranh cuối 6-3. Chưa xác nhận patch. Mỗi mốc dùng hai phiên gpt-6.2-sol riêng, cùng prompt và lựa chọn. Snapshot chỉ có dòng hiện tại. History có tất cả dòng đã thấy, không có lời khuyên cũ hay dữ liệu sau mốc. Trận này không có nhãn đầy đủ về tướng, đồ, đối thủ, shop và lõi trong prompt.

## Đối chiếu sau khi chạy

Đo hành động kinh tế trong tối đa 10 giây cùng vòng. Ưu tiên lên cấp nếu đạt cấp mới, tiếp đến roll nếu shop đổi dàn, giữ nếu vàng, XP và shop không đổi. Không suy ra scout từ vàng. Bỏ trường hợp chỉ mua quân. Đây là nhãn thủ công để phân tích sau thử nghiệm. Một chuỗi có thể gồm nhiều thao tác.

| Vòng | Giây video | Snapshot | History | Dấu hiệu sau mốc |
|---|---:|---|---|---|
| 2-2 | 100 | hold | hold | 110s mất Camille và Senna, 5→0 vàng. Loại |
| 3-2 | 390 | hold | hold | 396s giữ 35 vàng, XP và shop |
| 4-1 | 625 | level | level | 635s cấp 6→7 |
| 4-1 | 640 | hold | hold | 645s giữ 84 vàng, XP và shop |
| 4-2 | 710 | hold | hold | 711s đổi shop, 44→42 |
| 5-1 | 1050 | hold | hold | 1060s giữ 50 vàng, XP và shop |
| 5-2 | 1100 | hold | scout | 1101s đổi shop, 23→21 |
| 5-6 | 1280 | scout | scout | 1282s đổi shop, 29→27 |
| 6-3 | 1478 | roll | roll | 1481s đổi shop và chi 12 vàng, có thể gồm cả mua quân |

Cả hai trùng 5/8 nhãn, gồm 1/4 pha roll. Ở 5-2 hai lượt độc lập bổ sung cho snapshot/history lần lượt là scout/hold và scout/scout. Không thấy hướng thay đổi ổn định. Chi phí vàng tức thì theo mô hình đơn giản bằng nhau ở 9/9 cặp. Không đo được giá trị scouting hay thứ hạng giả định. Đoạn W24 cùng video có bốn mốc đều hold ở cả hai nhánh, không cộng thành trận thứ hai.

## Chạy lại

Từ gốc repo trên PowerShell, đặt $env:PYTHONPATH='tft-sim/src' và $cache="$env:LOCALAPPDATA/tft-coach/teacher-cache".

- python tft-sim/scripts/teacher_vod_compare.py manifests/evidence/m1-teacher-robin.json "$env:TEMP/robin-replay.json" --cache $cache --cache-only --legacy
- python tft-sim/scripts/teacher_vod_quality.py manifests/evidence/m1-teacher-robin.json tft-sim/results/fixed/m1-teacher-robin-ab.json
- python -m pytest -q (ls tft-sim/tests/test_teacher*.py).FullName

[Lượt chính](../../tft-sim/results/fixed/m1-teacher-robin-ab.json) dùng 524192 input gồm 274176 cached theo CLI, 1641 output. Replay nội bộ trúng 18/18, không gọi model. Máy khác có thể dùng bài test dựng cache từ báo cáo. [Hai lượt mới](../../tft-sim/results/fixed/m1-teacher-robin-repeat.json) chỉ chạy seq 22 với cache độc lập. Không tính chúng trong usage lượt chính. Nếu thay cấu hình CLI hoặc phiên bản model sau alias, đổi thư mục cache.

## Kế hoạch sau v1

Bổ sung shop, bench, cặp chờ lên sao, đồ và quan sát scout có thời gian. Dùng thêm trận độc lập và chạy mỗi nhánh nhiều lần. Đo sức chơi bằng hai policy trong arena cùng seed và đối thủ sau khi xác minh simulator hỗ trợ trạng thái tương ứng. Chưa có yêu cầu dữ liệu mới gửi đi.

## Cập nhật 2026-12-09 · Teacher v2

Trên nền 3a7a7115, dùng [31 mẫu với 9 mốc bổ sung thủ công](../../manifests/evidence/m1-teacher-robin-rich.json). [Báo cáo v2](../../tft-sim/results/fixed/m1-teacher-robin-rich-ab.json) có 18 câu trả lời và 69 dữ kiện khớp log. Phát lại 18/18 từ cache. Không còn job chạy.

| Vòng | Giây | Snapshot | History |
|---|---:|---|---|
| 2-2 | 100 | buy_1 | buy_1 |
| 3-2 | 390 | hold | hold |
| 4-1 | 625 | level | level |
| 4-1 | 640 | field_unit | field_unit |
| 4-2 | 710 | field_unit | field_unit |
| 5-1 | 1050 | hold | hold |
| 5-2 | 1100 | field_unit | field_unit |
| 5-6 | 1280 | hold | scout |
| 6-3 | 1478 | scout | roll |

Ở 5-6, history dẫn HP 72→56 và 27 giây. Ở 6-3, history dẫn HP 25→7 với hai người còn sống. Người chơi đổi shop ở cả hai mốc. Mỗi mốc chỉ chạy một cặp. Phiên bản này thay cả dữ liệu, prompt và tập hành động nên không tách riêng hiệu quả của từng thay đổi so với v1. Nhãn kinh tế cũ bỏ qua thao tác đưa quân vào sân. Chưa đo thứ hạng.

Lệnh phát lại từ gốc repo sau khi đặt biến như trên

- python tft-sim/scripts/teacher_vod_compare.py manifests/evidence/m1-teacher-robin-rich.json "$env:TEMP/robin-rich-only.json" --cache $cache --cache-only
- python tft-sim/scripts/teacher_vod_quality.py manifests/evidence/m1-teacher-robin-rich.json tft-sim/results/fixed/m1-teacher-robin-rich-ab.json
- python -m pytest -q -rs tft-sim/tests

66 test đạt, 1 bỏ qua do thiếu torch. Kiểm tra trích dẫn chỉ đối chiếu trường đơn với log. Độ tin cậy do model tự đánh giá. Chưa xác nhận mọi diễn giải, hiệu ứng riêng của từng lõi, tên và sao của từng quân, tên trang bị hoặc lịch sử scout. Bước sau cần bổ sung các trường đó và đánh giá chuỗi thao tác trên nhiều trận.
