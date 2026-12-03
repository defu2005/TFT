# Set 19 replay readiness implementation plan

> Dùng superpowers:executing-plans để triển khai và kiểm chứng từng chặng.

**Mục tiêu.** Làm cho ba hành động mua, roll và XP tiếp tục có dữ liệu đáng tin khi HUD đổi trạng thái hoặc người chơi đổi hạng. Dùng kết quả để đo pipeline với ảnh màn hình theo thời gian thực trong môi trường thử nghiệm.

**Kiến trúc.** Detector Python theo dõi từng frame gốc và áp dụng guard theo PTS. Bộ OCR dùng bằng chứng hình ảnh về hàng tự thân để chọn vùng HP. Replay Node tiếp tục dùng chung guard shop, economy, bench, TTL và bộ quyết định. Nguồn ảnh màn hình dùng cùng hợp đồng frame và quan sát, giữ dấu thời gian thu ảnh đến đầu ra.

**Công nghệ.** Python, Pillow, Tesseract, FFmpeg/FFprobe, Rust shop detector, Node.js và JSONL.

**Phạm vi sản phẩm.** [Bàn giao replay Set 19 tự động](../../handoffs/set19-auto-context-replay.md).

## Ràng buộc chung

- Bắt đầu từ `e9558fc6a8dbe5fde214bcc25c69670dce6900ca` trên nhánh `codex/set19-replay-readiness`. Commit riêng theo chặng, push nhánh và xác minh SHA trên origin. Quyết định merge tham chiếu quy tắc repo và quyền đã có.
- Dùng ảnh nhìn thấy trên màn hình. Mốc gắn nhãn và dữ liệu tương lai chỉ dùng để chấm sau chạy. Dữ liệu mơ hồ giữ `unknown` hoặc `null`. Tạm gác RAM và train model.
- Giữ tương thích chế độ planning thủ công, profile có ROI HP cố định và các pilot cũ. Mode tự động tiếp tục cần bằng chứng tự thân và planning theo PTS. Kiểm soát màu, độ phân giải và viewport theo profile. Không hardcode PTS, giá trị HP hay hàng cố định mới cho chế độ tự động.
- Lưu hash nguồn, PTS và các khoảng hiệu chỉnh/chấm tách biệt. Video, ảnh kích thước lớn và log đầy đủ ở ngoài Git.

## Chặng 1. Baseline và bộ chấm

- [ ] Tái xác minh hash Un33d và k3soju theo `docs/validation/set19-auto-context/`. Trích frame gốc quanh 6420–6435 và quanh lần đổi hàng HP trong round 4-3 của Un33d. Ghi cạnh nhau ảnh trước/sau, mốc PTS, dấu hiệu overlay và căn cứ nhận diện hàng người chơi.
- [ ] Khóa ảnh hiệu chỉnh và nhãn chấm riêng. Nhãn chấm gồm HP đọc được, HP bị che hoặc hàng mơ hồ, trạng thái guard, và ít nhất một lần tự thân đổi hàng. Tìm thêm VOD chưa dùng để hiệu chỉnh và ưu tiên ca có cùng dạng đổi hàng. Nếu clip đầu không có, thử nguồn khác, ghi cụ thể nhóm nào được kiểm chứng trên nguồn nào.
- [ ] Chạy baseline từ `e9558fc` hoặc tính lại bằng trace khớp SHA/profile/media. Bổ sung bộ chấm để đếm frame guard mở sai dù chưa phát gợi ý, HP đúng/sai/chưa biết, tỷ lệ bao phủ theo nguồn và trạng thái đổi hàng. Dùng hiện vật từ `docs/validation/set19-auto-context/score.py` và luật kiểm chứng PTS đang có.

## Chặng 2. Sửa hai frame mở sớm

- [ ] Dùng `scripts/test_set19_replay_context.py` khóa chuỗi fade và tái mở. Quan sát đủ tín hiệu ở các frame cuối của hiệu ứng và xác định tại sao `scripts/set19_replay_context.py` xác nhận sớm. Pin lỗi bằng crop nhỏ hoặc dữ liệu tổng hợp có đặc điểm đã kiểm trên ảnh nguồn.
- [ ] Giữ đóng trong lúc lớp phủ đang biến mất. Bổ sung tín hiệu lớp phủ hoặc yêu cầu chuỗi frame rõ liên tiếp khi mở lại, chọn cơ chế đơn giản nhất mà chấm ở cả khoảng giữ lại lẫn lúc shop mở hợp lệ. Thu hồi ở frame đầu bằng chứng âm hoặc mất bằng chứng, bỏ OCR trước mốc mở lại.
- [ ] Kiểm thử ở Node `src/replay/hudPlayback.test.js` khi detector đến trễ, OCR trả sau reopen và khi shop giữ nguyên. Đo độ trễ mở lại và đóng ở 60 FPS. Tiêu chí chặng gồm 0 frame mở sai trong khoảng fade có nhãn và 0 gợi ý stale trong các ca tranh chấp. Báo riêng nếu tăng thời gian chờ mở.

## Chặng 3. Nhận diện và đọc HP tự thân khi đổi hàng

- [ ] Viết test ở `scripts/test_set19_hud.py` cho hàng cũ/hàng mới, hai hàng cùng có số, điểm ảnh che bảng, màu layout lệch và hàng báo trùng khớp. Chọn căn cứ hình ảnh kết hợp dấu hiệu hàng tự thân và chân dung hoặc định danh của profile. Tránh chỉ chọn hàng có số OCR rõ nhất.
- [ ] Mở rộng `Set19HudReader` trong `scripts/hud_set19.py` và profile Un33d. Ưu tiên quét vùng nhận diện nhẹ rồi OCR riêng vùng HP thuộc hàng duy nhất đã khớp. Giữ cơ chế OCR đồng thuận hiện tại. Sửa `hud_boxes` hoặc `video_crops` nếu bóng cạnh/ROI ngoài crop. Giữ HP null nếu không xác minh được hàng hay chữ số, log lý do và bằng chứng đủ để kiểm lại.
- [ ] Kiểm lại nguồn 4-1, 4-2 và sau khi đổi hạng ở 4-3, và nguồn độc lập. Đạt ít nhất một dãy liên tiếp có HP đúng sau đổi hàng và 0 HP từ hàng đối thủ trong các mốc chấm. Chứng minh engine nhận dữ liệu hợp lệ ở 4-3. Ghi rõ hành động ra hoặc lý do chiến thuật hợp lệ khi bỏ qua. Đo tác động p95 trên cùng media và cấu hình.

## Chặng 4. Hồi quy và quyết định tích hợp

- [ ] Chạy lại Un33d 190 giây, k3soju 112 giây và VOD giữ lại ở 1×, stride 6 trên nguồn 60 FPS. Báo p50/p95, số mẫu bị bỏ, tỷ lệ đủ trường, độ phủ lớp và gợi ý mua/roll/XP. Duy trì gợi ý hợp lệ ở ít nhất hai round, 0 gợi ý mới ở khoảng đóng có nhãn và 0 gợi ý cũ sau mốc đóng.
- [ ] Chạy benchmark Varus, roll 0 và 2 vàng, Scarra và hai ca XP. Chạy `npm test`, `cargo test --locked --manifest-path rust/shop-change/Cargo.toml`, `python3 -m unittest discover -s scripts -p 'test*.py'`. Ghi kết quả và lý do fixture bỏ qua.
- [ ] Chuẩn bị handoff nhập nhánh gồm baseline và số đo sau thay đổi, lệnh chạy lại, thay đổi hợp đồng dữ liệu, lớp chưa đủ mẫu và SHA. Kiểm lại diff với nhánh nền và xác minh nhánh origin.

## Chặng 5. Nguồn ảnh màn hình và đo đầu cuối

- [ ] Rà `src/ingest/capture.js`, `scripts/hud-reader.py`, `scripts/read-set19-vod-hud.py` và đường worker đồng hồ hiện tại. Chọn một đường capture màn hình tối thiểu, tách adapter nguồn khỏi nhận diện và quyết định. Giữ frame ID, thời điểm thu ảnh monotonic, kích thước/viewport, và định nghĩa rõ clock dùng cho độ tuổi gợi ý.
- [ ] Tạo đường thử local hoặc Cloud desktop với trình phát replay theo thời gian thực. Nếu có thể, đưa frame đã chụp qua reader, detector ngữ cảnh và shop guard hiện có, ưu tiên frame mới khi đầu vào dồn hàng. Kiểm thử frame trễ/thiếu, mất capture, thay đổi kích thước và engine không nhận giá trị cũ sau chuyển cảnh. Tái dùng bộ quyết định, giới hạn công việc ở một adapter capture, một lần đo có thể chạy lại.
- [ ] Đo capture → OCR → quyết định → phát/thu hồi. Báo p50/p95 từng phần, throughput, mẫu bỏ và những lần đóng do thiếu chứng cứ trên ít nhất một đoạn có chuyển cảnh hoặc mất ảnh. Khi chưa có máy đấu thật, dùng replay được phát trên màn hình để chấm đường capture. Ghi các điều kiện còn cần đo trên máy chơi thật.

## Điều kiện kết thúc goal

Các chặng có commit và handoff tái hiện được. Hai frame lỗi fade đã được chặn và không có frame mở sai trong khoảng fade đã khóa. HP đổi hàng đạt ca chấm và giữ null khi mơ hồ. Tập replay và sáu clip legacy đạt điều kiện đã ghi. Đường capture có benchmark thực từ ảnh màn hình hoặc có bằng chứng blocker cụ thể sau khi đã thử một đường thay thế; goal tiếp tục cho đến khi xử lý được các phần có thể làm độc lập.
