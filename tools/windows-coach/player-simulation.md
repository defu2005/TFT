# Bàn thử người chơi synthetic

**Live `NOT_RUN`.** Mở **TFT Coach.pyw** bằng File Explorer. Chọn **Mô phỏng thao tác người chơi** → **Bắt đầu**. Bàn thử có lưới 3×3, dãy dự bị và hình tự vẽ. Chọn bất kỳ ghế **02–08** để scout, hoặc **01 · Bàn mình** để quay về rồi kéo quân Jade từ P1 sang P3. Dòng **Đang xem ghế…** nhận diện bàn hiện hành. **Dừng** hoặc **Dừng và lưu bằng chứng** kết thúc ca. **Mở bằng chứng** mở thư mục ca dưới `%LOCALAPPDATA%\TFTCoach\sessions`. Cần Python/Tk và Pillow 10.1+. Chế độ **Mô phỏng** cũ vẫn chạy proof BUY #70/#64.

| Nhóm thao tác | Đã chạy trong mô hình qua UI | Phần còn thiếu để mô phỏng trọn trận thực tế |
| --- | --- | --- |
| Mua, bán, roll, XP | Mua vào ô dự bị trống, bán quân đã chọn, roll đổi tập offer cố định, mua XP và lên cấp theo điểm tích lũy | Pool và odds thật, giá theo tướng/cấp, sao, tiền/lãi và các biến thể shop |
| Bench, board, đổi ô | Kéo quân theo hai chiều, di chuyển trong vùng, hoán đổi khi ô đích có quân | Kích thước, quy tắc sức chứa và các tương tác nâng cấp của trận đầy đủ |
| Trang bị | Gắn một Lens có sẵn lên quân đã chọn; bán quân trả Lens về kho | Nhặt, chuyển, ghép, hiệu ứng và giới hạn trang bị theo luật trận |
| Lựa chọn theo vòng | Vòng 2 có lựa chọn vàng hoặc trang bị bằng nút | Carousel, augment và chuỗi lựa chọn khác theo vòng |
| Scouting và về bàn mình | Tám ghế gồm bảy bàn đối thủ riêng; chuyển trực tiếp giữa các ghế và khóa thao tác quân khi scout | Hành vi đối thủ và bàn cập nhật theo vòng |
| Chờ và hết pha | Nút chờ chuyển planning/combat; mỗi ca có ba vòng | Đồng hồ tự chạy, combat và kết quả pha |
| Kết thúc trận | Nút Kết thúc trận hoặc hết combat vòng 3 lưu trạng thái ended | Điều kiện thắng/thua, máu, loại người chơi và xếp hạng |

Timeline UTF-8 `tft.player.sim.v1` ghi actor, target, intent, dispatch, frame trước/sau, quan sát và outcome. `seq` giữ thứ tự khi hai mốc `tUs` trùng. Frame PNG là ảnh bàn đã đưa vào Canvas, vẽ từ trạng thái của ca. Khi scout, ảnh và snapshot chỉ có bàn ghế được chọn; cửa hàng, bench và dữ liệu bàn mình chỉ hiện khi về ghế 01. Manifest giữ hash timeline và từng PNG, trạng thái cuối và kết quả phát lại các intent cùng thời điểm từ đầu. Ca mới ghi scenario `tabletop-8-seats`; bộ replay vẫn đọc ca hai đối thủ `tabletop-1`. Nếu không ghi được frame, quan sát trả `unknown`. Sai tọa độ, sai bàn, hết hạn và attempt trùng được kiểm tại lớp mô hình; UI không gửi input ra ngoài bàn thử. Bảy đối thủ là fixture tĩnh.

Scorer #64 tại `add2b7e9f309be255c6e2ee3725e038f0c889aa4` nhận action BUY theo tướng/ô, roll và XP trong contract thẻ gợi ý. Test kiểm #64 từ chối action move. Timeline bàn thử có schema riêng cho thao tác người chơi, dùng so khớp frame trạng thái và replay xác định. Proof BUY cũ tiếp tục dùng scorer #64 nguyên trạng.

Base GUI #80 `c3bca9a77530c1cc828e8d84f1bec940309a2cc`, runner #70 `744ed1d9c5319c2aae17abceb0d847205eb1a72c`. Kiểm thử bằng `python -B -m unittest discover -s tools/windows-coach -v` với display Tk. Đặt ba checkout ghim như [hướng dẫn](README.md) để kiểm đồng thời proof BUY và giới hạn scorer. Windows fixture CI chạy qua nút Tk và sự kiện chuột synthetic.
