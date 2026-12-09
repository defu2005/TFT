# Kế hoạch nhặt và xác nhận phần thưởng TFT

> Agent triển khai theo từng luồng với subagent-driven-development hoặc executing-plans. Mỗi luồng báo tiến độ và bằng chứng qua orchestrator. Chỉ triển khai mã sau bước cập nhật tài liệu của lượt này.

**Mục tiêu** Nhặt được các phần thưởng nhìn thấy trong phạm vi Set 19 và cập nhật đúng những gì đã nhận, kể cả vàng rời có thể nhặt ngay trước một lần roll.

**Thiết kế** Dữ liệu và vision báo lớp, bbox, độ tin cậy và mã theo dõi tạm theo mục tiêu. Runner xác minh lại trước khi đi nhặt, theo dõi mục tiêu qua bàn và chuyển sang đọc phần thưởng phát sinh. Replay và simulator dùng cùng kiểu sự kiện. Dùng detector hiện tại, Python/Pillow/NumPy và HUD reader làm baseline. [Quyết định kỹ thuật](../../technical-decisions.md) · [Roadmap M1](2026-12-08-tft-coach-roadmap.md).

## Phạm vi nghiệm thu

| Nhóm | Ca cần có |
|---|---|
| Orb | Trắng/xám, xanh, vàng, kim cương (Prismatic), orb mảnh nếu ảnh xác nhận là lớp riêng, và biến thể có cùng hình/khác nguồn. Nhiều orb đồng thời, cùng màu, che nhau, di chuyển hoặc mất khỏi ảnh do góc nhìn. |
| Kinh tế | Vàng tự cộng, vàng rời cần nhặt, orb mở ra nhiều đồng, nhặt nhiều đợt rồi roll, đồng chưa nhặt, thu nhập hoặc bán quân sát thời điểm nhặt, vàng không đọc được và đếm đôi sau khi mất/khôi phục góc nhìn. |
| Phần thưởng | Vàng, item/mảnh, quân vào bench, tiêu hao, đe mảnh/đe trang bị, màn chọn, hỗn hợp. Xác minh theo bề mặt hiện có, cả bench hoặc khu item đầy. Nếu còn chờ lựa chọn hoặc phần thưởng chưa vào kho thì ghi trạng thái đang chờ. |
| Nhiễu và nguồn loot | PvE, encounter/portal, trait/augment và biến thể đã quan sát theo patch. Phân biệt ánh sáng, kỹ năng, hiệu ứng đồng, shop và bàn đối thủ. Dùng nhãn chưa biết cho biến thể chưa đọc ra, đưa vào danh sách cần mẫu. |

Ghi kết quả riêng theo loại phần thưởng và nguồn. Mỗi mục tiêu chỉ có một thao tác đang chờ và mỗi biên nhận gắn với đúng mục tiêu. Nếu nhận được một phần, giữ từng khoản đã xác minh và phần còn chờ. Khi hiện bảng chọn, tạm dừng thao tác shop cho đến khi xác nhận màn đã đóng. Màu orb không xác định sẵn nội dung. Đe và bảng chọn cần bằng chứng đúng vật thể trước, đúng màn sau khi mở và món xuất hiện sau lựa chọn. Nếu còn một đồng trên bàn, vàng đó vẫn ở trạng thái chờ và policy chỉ dùng số dư HUD.

## Giao song song

| Luồng | Phạm vi và đầu ra | Estimate từ lúc bắt đầu |
|---|---|---|
| A · Dữ liệu và nhãn | Tìm ảnh/VOD hiện có. Ghi ngày giờ livestream, khu vực thực tế, bản game và căn cứ hoặc chưa rõ. Gắn bbox, ID mục tiêu tạm, trước/sau mở, đầu ra và ca âm. Tách theo trận/VOD gốc trước khi dùng. | 0,5–1 ngày ra tập đầu. Orb hiếm và đe chạy tìm song song. |
| B · Vision | Mở rộng detector hiện tại trong `packages/local-vision` với hợp đồng trên. Kiểm nhiều mục tiêu, theo dõi riêng và phân biệt đồng vàng với orb vàng. Đo recall, nhầm mục tiêu và p95 theo lớp trên máy runner. Dùng crop trước, cân nhắc model nhỏ nếu baseline không đạt. | 1–2 ngày cho lớp có ảnh. |
| C · Runner và biên nhận | Dùng fixture để làm trước trong `scripts/window-student.py`. Lập đường đi từ ảnh mới, khóa mục tiêu, ghi vàng trước/sau và kiểm bench/kho/bảng chọn. Tiếp tục quan sát khi mất góc nhìn, không gửi chuột lặp vào đích cũ chưa rõ. | 1–2 ngày song song với B. |
| D · Replay, simulator và audit | Dùng fixture độc lập kiểm vàng đang chờ, vàng cộng thẳng, nhặt rồi roll, phần thưởng hỗn hợp và trùng sự kiện. Replay dữ liệu thật giữ riêng sau khi A bàn giao. GPT Gateway xhigh kiểm lỗi gán nguồn/đếm đôi và so biên nhận. | 1–2 ngày song song. |

- [ ] Ngày đầu khóa hợp đồng sự kiện và vùng sửa. A giữ nhãn, B giữ detector, C giữ runtime, D giữ replay và fixture đối chứng. Ba luồng kỹ thuật chạy bằng fixture trước khi có đủ clip thật. Orchestrator gộp sau khi đối chiếu hash tập ảnh và phiên bản hợp đồng.
- [ ] Ghép detector + runner ở chế độ chỉ quan sát trước. So trước/sau và xuất ma trận theo lớp với hit/miss, nhầm mục tiêu, xác nhận đúng/sai, độ trễ p50/p95 và số ca chưa có mẫu. Ca âm dùng để kiểm không gửi nhầm chuột, không lặp click khi receipt còn chờ và không cộng vàng hai lần.
- [ ] Mở thao tác theo lớp đã đạt. Nghiệm thu bằng clip thật có trước/sau cho từng lớp, replay ca biên và lượt Live/PBE liên tục trong phạm vi được phép. Ghi video, thao tác, màn chọn và số dư giữ riêng cho audit. Các case hiếm có thể chứng minh ở lượt thử riêng, không cần cùng xuất hiện trong một trận.
- [ ] Sau mỗi mốc, báo kế hoạch/thực tế, revision, loại đã nghiệm thu, số lượt đánh sai và điểm còn chờ mẫu. Chạy lại ca cũ khi mở lớp mới.

## ETA và đường găng

**2–3 ngày làm việc** cho bản thử từ ảnh đã có. **5–8 ngày làm việc** để nghiệm thu phạm vi đã liệt kê nếu sớm có clip trước/sau cho orb kim cương, vàng rời và cả hai loại đe. Nếu các lớp hiếm thiếu clip đúng patch, dự trù thêm **2–5 ngày** thu thập/đối chiếu, tùy thời điểm xuất hiện. Nếu phải tự đợi các sự kiện hiếm trong nhiều lượt Live, dự kiến **2–3 tuần lịch** cho nghiệm thu đủ lớp. Có thể nghiệm thu và bật từng lớp trước. Đây là ước lượng riêng cho loot, giả định bốn luồng kỹ thuật có thể tiến hành đồng thời.

Điểm không rút ngắn bằng thêm agent là có ca thật đúng phiên bản, chờ chuỗi phần thưởng giải quyết trên màn hình, và thời gian chạy trận Live/PBE đầy đủ. Trận đối chứng gần nhất ghi khoảng 21 phút từ lobby đến kết quả. Hai lượt đối chứng liên tục cần TFT ở tiền cảnh để nghiệm thu thao tác, đồng thời dùng replay độc lập cho ca hiếm. Có thể chạy replay của nhiều loại song song và triển khai detector/runner bằng fixture ngay khi giao việc. [Biên bản trận đối chứng](../../../manifests/evidence/m1-live-normal-recovery-pilot.json).


### Kết quả gói đầu

- [x] Registry và hợp đồng fixture đã chạy; chỉ xanh có cờ chạy. Trắng/xám được ghi shadow. Hai lớp đã được đối chiếu trên ảnh thực, chưa có bộ holdout đủ lớp.
- [x] Replay kiểm vàng trực tiếp, orb sinh hai đồng, nhặt lần lượt, mơ hồ do nguồn khác và nhận biên nhận lặp.
- [ ] Tìm ảnh trước/sau đúng patch cho đồng rời, orb vàng, kim cương, orb mảnh và hai loại đe. Tài liệu cộng đồng gọi riêng nhóm component orb, dùng làm đầu mối tìm footage. Clip tiêu đề Prismatic chưa xác minh được timestamp trong trận, khu vực hoặc bản client. [Bảng tham khảo](https://tftez.gg/info/rounds-loot/) · [Clip cần xem](https://www.youtube.com/watch?v=IXOoNVo1hQc)
- [ ] Nghiệm thu click Live, biên nhận đồ/tướng/đe và ca còn vàng trên bàn trước khi roll.
