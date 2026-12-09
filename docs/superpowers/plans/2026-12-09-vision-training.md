# Kế hoạch huấn luyện vision cho TFT Live

> Agent triển khai theo từng gói và báo lại revision, lệnh chạy, dữ liệu đầu vào, kết quả và phần chưa xác minh trước khi đề nghị tích hợp.

Mục tiêu là đọc nhanh HUD và nhận diện tướng từ ảnh người chơi nhìn thấy. Dùng bộ đọc đang chạy làm đối chứng trong khi đánh giá bộ mẫu chữ số, Tiny CNN và YOLO độc lập. Dữ liệu vision của runner gồm ảnh HUD và thông tin phiên bản có thể xác minh từ nguồn. Kế hoạch này nối các hạng mục vision trong [backlog](../../autonomous-backlog.json) và phần còn mở của [handoff](../../../HANDOFF.md) với vòng chơi Live Normal.

## Nhánh A · So sánh bộ vision trên ảnh Live

- [ ] Chốt tập ảnh bằng SHA-256, ghi phiên bản, layout và phần HUD bị che. Ưu tiên cặp ảnh từ các lần mua tướng và mua XP để đo khả năng nhận ra chuyển đổi.
- [ ] Chạy `LocalHudVisionReader` với bộ mẫu Set 19 hiện có và Tesseract trên cùng ảnh. Thu thời gian p50/p95, tỷ lệ mỗi trường có kết quả và độ đồng thuận. Chỉ gọi là độ chính xác khi có nhãn đối chiếu độc lập. Đo vàng, cấp và XP riêng trước khi mở rộng sang máu, vòng hoặc tên tướng.
- [ ] Kiểm riêng lần lên cấp, ô shop trống, HUD bị che và layout khác chuẩn. Chạy thử luồng nhận diện phía sau runner để đo chi phí thêm. Giữ thông tin runner dùng để gửi chuột theo đường đang được nghiệm thu trong lần đối chiếu này.

## Nhánh B · Huấn luyện mô hình chữ số Tiny CNN

- [ ] Xác minh gói calibration có ảnh thật, vùng chữ số có nhãn và nguồn VOD/phiên bản rõ. Dùng quy tắc tách theo VOD gốc của dự án. Không đưa ảnh đánh giá kín vào huấn luyện, chọn cấu hình hoặc tăng dữ liệu.
- [ ] Chạy chế độ kiểm dữ liệu của [trainer](../../../packages/local-vision/scripts/train_tiny_cnn_colab.py), rồi train bản nhỏ và xuất ONNX với manifest lưu seed, revision script, hash dữ liệu/weights, số lượng và môi trường. Dùng GPU hoặc Colab sẵn có nếu môi trường đã sẵn sàng. Gắn nhãn rõ nếu một lần chạy chỉ kiểm đường xuất model trên ảnh tổng hợp.
- [ ] Đo model trên tập giữ riêng cùng baseline mẫu và Tesseract. Mốc G1 là ≥90% trên mẫu đủ điều kiện, không ép dữ liệu chưa đọc được thành số và p95 dưới 15 ms cho đường đọc cục bộ. Đo thêm riêng lỗi đọc giá và XP quanh lúc bấm trước khi dùng làm đầu vào gửi chuột. Biên bản G1 cũ của bộ mẫu không được dùng làm kết quả của Tiny CNN.

## Nhánh C · Huấn luyện nhận diện tướng bằng YOLO

- [ ] Tìm bundle đã ghi trong handoff hoặc tái tạo từ ảnh đã gắn nhãn được phép dùng. Xác minh số ảnh và box, kiểm hash trùng, tách train/validation theo trận và VOD gốc. Giữ phép đo từ bundle cũ để đối chiếu nếu phải dùng một tập mới.
- [ ] Chạy train thử với gói [export](../../../tools/swarm-factory/export_yolo_board_dataset.py) và [đóng gói Colab](../../../tools/swarm-factory/prepare_yolo_colab_bundle.py) có sẵn. Báo mAP50, precision/recall ở các ô quân dễ nhầm và độ trễ ONNX trên CPU. Kiểm cả bàn của mình, bench, resize và giao diện bị che.
- [ ] Nối detector đã đạt mức đo vào backend vision để so với bộ dò thanh máu. Trước khi cho phép kéo quân bằng kết quả đó, kiểm nhận diện đúng nguồn/đích và biên nhận quân thực sự đổi ô trên replay.

## Báo cáo nghiệm thu

Lưu ảnh và weights ở nơi được phép, giữ trong Git cấu hình, hash và số liệu tổng hợp. Sau mỗi nhánh, ghi rõ dữ liệu đã chạy, độ trễ, phạm vi layout, lỗi còn mở và quyết định có đưa vào đường Live hay tiếp tục đối chiếu. Tổng hợp kết quả độc lập trước khi thay quyền ra quyết định trong runner. Mốc thời gian ban đầu là 0,5–1 ngày cho so sánh HUD, 1–2 ngày cho Tiny CNN khi tập calibration sẵn sàng, 3–7 ngày cho bổ sung dữ liệu và xác minh YOLO trên nhiều layout.
