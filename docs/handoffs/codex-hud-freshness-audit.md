# Audit độ mới của HUD trên VOD file02

Ngày 2026-11-30. Nhánh **codex/hud-freshness-audit**, dựa trên **2f28c683**. Audit dùng 1.449 event OCR từ collector v2 của Nifty và ba tệp nhãn tay, mỗi tệp 60 mốc. Đây là ba bộ nhãn của cùng một trận. Trích bằng Git từ **ba387bf9**. SHA-256 log OCR là **4fa30fe5f29ef15f4ecea105d54d5e45b2732cc53bb37edd08e0643a8a36137d**. Bản ghi collector khai báo **f54939a** ở trường reader_commit. Đợt này chưa replay lại video gốc. [Log, nhãn và báo cáo gốc](https://github.com/defu2005/TFT/tree/ba387bf910a7f3a8104d3cc654d7d2c56d21fa3a/data/hud-audit)

## Phép đo

- Tại mốc nhãn, chỉ dùng sự kiện cuối cùng của cùng trường có thời gian nhỏ hơn hoặc bằng mốc đó. Giá trị null đã rút lại chặn mọi giá trị cũ. Tách các trường thiếu do stale, đã rút lại hoặc chưa có event. HUD một phần chỉ chấm trường được ghi nhãn.
- So sánh các cửa sổ 0, 1.000, 2.000 và 5.000 ms. Kết quả 5.000 ms khớp báo cáo gốc ở **18/18 cặp trường × bộ nhãn** cho số nhãn, số lần phát và số sai, cùng **3/3** số khung phát giá trị khi HUD bị che.
- Ở heldout2, từ 5 giây xuống 1 giây, timer đúng **17** ở cả hai cửa sổ. Số sai giảm **16 → 9**, và số khung phát khi HUD bị che ở bất kỳ trường nào giảm **1 → 0**. Độ phủ giảm ở stage từ **7/47 → 2/47**, vàng **3/38 → 1/38**, cấp **2/39 → 1/39**, XP **2/39 → 1/39**.
- Timer ở heldout1 giảm lỗi **28 → 13** và số đúng **17 → 15**. Ở val3, lỗi giảm **13 → 7** và số đúng **30 → 29**. Chưa chốt ngưỡng dùng chung cho các trận khác. Cửa sổ freshness là phép lọc phát lại, chưa phải đo độ trễ capture. HP và shop nằm ngoài schema của collector v2 này.

## Chạy lại

Trích bốn JSONL của đúng commit nguồn ra ngoài Git. Có thể đối chiếu cửa sổ 5 giây với **score_file02_collect_v2.json** cùng commit.

~~~powershell
python -B scripts/hud-campaign/audit_collector_freshness.py file02_collect_v2.jsonl heldout_labels_file02.jsonl heldout2_labels_file02.jsonl val3_labels_file02.jsonl
python -B -m unittest discover -s scripts/hud-campaign -p test_audit_collector_freshness.py
~~~

Kết quả JSON gồm hash log và từng bộ nhãn, số trường quan sát được, độ phủ, độ đúng và tỷ lệ phát sai hoặc phát khi HUD bị che. Báo cáo, log và nhãn đã trích nằm dưới **%LOCALAPPDATA%/tft-capture-evidence/hud-freshness-file02-20261130/**. G1 vẫn cần bằng chứng media gốc, quyền sử dụng và nhiều trận độc lập. Phép thử này chưa có dữ liệu mobile.
