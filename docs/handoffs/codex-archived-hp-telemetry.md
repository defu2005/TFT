# Bổ sung HP có provenance vào replay trận file01

Ngày 2026-11-30. Nhánh **codex/archived-hp-telemetry**, dựa trên **37cdcc5f**. Mẫu dùng VOD **2924500482**, đoạn **210–2.940 giây** theo sổ nguồn. Replay ghép log HUD Set 18 **1b4c4689** với collector Nifty v1 và chú thích **collector_labels_file01.jsonl** từ **ba387bf9**. [Sổ nguồn file01](https://github.com/defu2005/TFT/blob/ba387bf910a7f3a8104d3cc654d7d2c56d21fa3a/docs/agents/sources/2924500482-210.md) · [Chú thích lưu trữ](https://github.com/defu2005/TFT/blob/ba387bf910a7f3a8104d3cc654d7d2c56d21fa3a/data/hud-audit/collector_labels_file01.jsonl)

## Quy tắc dữ liệu

Nhánh này dùng chú thích file01 như một nguồn HP cho replay. Các nhãn giữ riêng file02 không được đưa vào đầu vào. Adapter chỉ phát trường HP từ chú thích file01. Khi số HP khớp với giá trị trên hàng đã định danh của người chơi, đánh dấu observed. Thiếu hàng hoặc thanh máu đối chiếu thì giữ estimated. Hai giá trị bất đồng cho conflict với null. Thiếu số HP cho unknown.

Đây là kiểm tra nhất quán nội bộ của chú thích. Chưa có lần đọc độc lập trên video gốc để xác nhận độ đúng HP. Giữ timestamp và tham chiếu SHA-256 theo dòng, không gia hạn giá trị sang các vòng tiếp theo. Patch **18.6** còn là khai báo từ sổ nguồn. Replay giữ patch null vì chưa kiểm chứng bản chạy từ video gốc.

## Chạy lại

Dùng cấu trúc alignment hiện có. Đặt đoạn nguồn thành **210000–2940000 ms**, manifest HUD dùng **mediaOriginMs = 210000**. **nifty** trỏ đến **file01_collect_v1.jsonl**. Thêm entry sau với checksum thực.

~~~json
"manualHp": {
  "file": "hp.jsonl",
  "sha256": "<sha256-of-collector_labels_file01.jsonl>",
  "source": "01-boxbox-2924500482-00210.mp4",
  "version": "nifty-file01-ba387bf9"
}
~~~

~~~powershell
node scripts/replay-observation-timeline.js hud-archive-alignment alignment.json 250 > timeline.jsonl
~~~

## Kết quả

Replay nhận **9.802 khung HUD**, **119 sự kiện Nifty hỗ trợ** và **60 chú thích HP**, gồm **42 observed, 7 estimated, 11 unknown**. Bỏ qua 17 sự kiện ngoài hợp đồng V1.

| Cửa sổ | Snapshot | Cùng có HP và vàng | Có thêm stage | Đủ cổng replay |
| --- | ---: | ---: | ---: | ---: |
| 250 ms | 10.787 | 56 | 2 | 0 |
| 1.000 ms | 10.031 | 138 | 6 | 0 |

Số snapshot có thể nhiều hơn số chú thích vì một bản đọc còn hạn có thể xuất hiện ở nhiều snapshot. Hai lượt 250 ms cho cùng SHA-256 **5d983908ed706efb19f626c805bb9d20ab5bf0d9eb8181d8550c17f8eecd233f** trên JSONL UTF-8/LF. Manifest và báo cáo lưu ngoài Git dưới **%LOCALAPPDATA%/tft-capture-evidence/hud-timeline-20261130/aligned-file01/**.

Cổng replay còn thiếu patch đã xác minh, level quan sát đúng thời điểm và shop có đủ ID, cost và giá. G1/G2 vẫn cần media gốc và nhãn đối chiếu độc lập. Đây là nguồn archival trên PC, chưa có dữ liệu mobile.
