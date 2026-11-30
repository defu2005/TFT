# Đối chiếu shop HUD và catalog Set 18

Ngày 2026-11-30. Nhánh **codex/hud-shop-knowledge**, dựa trên **7a643687**. Audit tùy chọn trong replay xác minh SHA-256 của bundle OCR bằng quy trình hiện có và ghi hash hai catalog dùng để đối chiếu. Nó kiểm cùng set, ID, tên đã chuẩn hoá và bậc tướng. Nếu ID vắng, tên hoặc bậc bất đồng, hoặc collector không báo bậc, kết quả nêu riêng nguyên nhân. Giá giữ theo dữ liệu do collector phát. Trường cost trong Observation V1 và quyết định abstain giữ nguyên.

## Cách chạy

~~~powershell
node scripts/replay-hud-evidence.js replay manifest.json --report-only --shop-knowledge src/data/set18-hud.json src/data/set18.json
~~~

Trong **report.shopKnowledge**, slot **candidate** có ID, tên, bậc khớp hai catalog và bậc trong row collector. Khung ứng viên đủ shop cần năm ô đều là ô trống rõ ràng hoặc tướng candidate có giá. Thẻ đặc biệt được tính riêng. Hash và contentVersion của catalog chỉ nhận diện phiên bản đã dùng. Audit luôn xuất **catalogPatchVerified=false** vì chưa có bằng chứng liên kết bản catalog với bản game trên media.

## Kết quả

Đã chạy lại **23/23 manifest** từ log OCR ghim ở **1b4c4689**. Dùng catalog OCR hiện tại và roster CDragon có contentVersion **16.23.8406595+branch.releases-16-23.content.release**. Số liệu gồm toàn bộ **174.492 khung** của các log, kể cả lúc shop không đọc được. [Nguồn archive](https://github.com/defu2005/TFT/tree/1b4c468910124715961944b42f3ce4eaa1ffc345/data/hud-logs/set18)

| Chỉ số | Kết quả |
| --- | ---: |
| Ô tướng ứng viên khớp catalog | 380.821 |
| Ô tướng ứng viên có giá / thiếu giá | 379.633 / 1.188 |
| Ô ứng viên có giá khác bậc | 2.163 |
| Ô thẻ đặc biệt | 179 |
| Ô chưa đọc được | 491.460 |
| Khung ứng viên đủ năm ô | 31.787 |
| Khung đã đưa vào Decision Engine | 0 |

Catalog OCR hiện tại đã từng được nối lại với roster theo tên. Độ khớp giữa hai catalog và collector chưa xác nhận nhận dạng trực tiếp trên hình gốc. Kết quả giá khác bậc chưa được chấm riêng theo ảnh và không dùng để suy ra loại giao dịch hay lỗi OCR. Báo cáo đầy đủ theo từng log và ví dụ có evidence ID nằm trong **%LOCALAPPDATA%/tft-capture-evidence/hud-timeline-20261130/shop-knowledge-report.json**.

G1/G2 vẫn cần media hợp lệ, patch có bằng chứng và nhãn độc lập. Phần shop này cho thấy khả năng nối candidate ID và bậc mà vẫn bảo toàn giá, ô chưa đọc và offer.
