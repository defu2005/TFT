# Ghép hai log HUD của cùng đoạn VOD

Ngày 2026-11-30. Nhánh **codex/archived-hud-alignment**, dựa trên **e8ff4e32**. Hai sổ nguồn ghim cùng VOD **2924500482**, đoạn **3.180–5.350 giây** và tệp cắt file02. Giữ bộ nhãn Nifty làm tham chiếu kiểm tra. [Sổ chiến dịch](https://github.com/defu2005/TFT/blob/1b4c468910124715961944b42f3ce4eaa1ffc345/docs/hud-validation/set18-campaign.json) · [Sổ nguồn và phạm vi sử dụng](https://github.com/defu2005/TFT/blob/ba387bf910a7f3a8104d3cc654d7d2c56d21fa3a/docs/agents/sources/2924500482-3180.md)

## Luồng replay

Đối chiếu SHA-256 của log Nifty và manifest HUD, sau đó kiểm tiếp hash bên trong manifest HUD. Dùng 0 ms ở đầu đoạn cắt làm gốc chung. Đối chiếu nguồn ở mức VOD và mốc cắt đã lưu, chưa đo độ lệch giữa khung hình của từng bộ đọc. Patch 18.6 nằm trong sổ nguồn và vẫn để null trong dữ liệu replay vì lượt này chưa xác minh patch từ media.

Chuyển sự kiện thay đổi gold, level, stage/round và XP sang **tft.observation.delta.v1**. Giá trị rút lại trở thành unknown. Các sự kiện không gia hạn bản đọc của trường khác. Timer và streak nằm ngoài hợp đồng kinh tế hiện tại. Hai log dùng cùng VOD nên độ khớp giữa chúng không phải đối chứng độc lập. Dừng replay ở timestamp cuối có bằng chứng.

## Chạy

Bên cạnh log Nifty và manifest HUD đã seal, lưu một tệp JSON theo cấu trúc dưới đây. Dùng SHA-256 thực của từng tệp; manifest HUD cần mediaOriginMs là 3180000.

~~~json
{
  "schema": "tft.hud-archive-alignment.v1",
  "vodId": "2924500482",
  "sourceStartMs": 3180000,
  "sourceEndMs": 5350000,
  "alignmentReference": "Reference to both archived source records",
  "hud": {"file": "manifest.json", "sha256": "<sha256-of-manifest>"},
  "nifty": {
    "file": "nifty.jsonl",
    "sha256": "<sha256-of-collector-log>",
    "source": "02-boxbox-2924500482-03180.mp4"
  }
}
~~~

~~~powershell
node scripts/replay-observation-timeline.js hud-archive-alignment alignment.json 250 > aligned.jsonl
~~~

## Kết quả

**7.629 khung HUD** và **260 sự kiện Nifty được hỗ trợ**. Bỏ qua **1.189** sự kiện timer/streak ngoài schema. Ở 250 ms có **8.561 snapshot**, gồm 98 snapshot có stage/round và 34 có XP. Ở 1.000 ms có **7.808 snapshot**, trong đó 14 snapshot báo giá trị vàng mâu thuẫn. Cửa sổ đo được tính từ thời điểm event đã lưu. Event collector chỉ xuất khi giá trị thay đổi hoặc bị rút lại, nên có thể bỏ thiếu các lần đọc lại cùng giá trị.

Chấm bằng nhãn giữ riêng **heldout2**, chọn snapshot cuối có timestamp nhỏ hơn hoặc bằng mốc nhãn trong đoạn đã thu. Với cửa sổ 250 ms, vàng phát **26/38**, đúng **24/26**. Stage/round, cấp và XP đều thiếu tại các mốc có nhãn. Ở 1.000 ms, vàng phát **28/38**, đúng **25/28**, stage/round đúng **2/47**, cấp **1/39**, XP **1/39**. Mẫu số độ phủ là số mốc có nhãn của từng trường. Chưa chọn ngưỡng cho mọi trận.

Tất cả snapshot vẫn bị chặn ở cổng replay kinh tế. Hai log còn thiếu HP và patch xác minh. Kết quả biểu thị tiến độ tích hợp hai producer, chưa nghiệm thu G1/G2. Manifest, timeline và báo cáo lỗi/nhãn giữ ngoài Git dưới **%LOCALAPPDATA%/tft-capture-evidence/hud-timeline-20261130/aligned/**.
