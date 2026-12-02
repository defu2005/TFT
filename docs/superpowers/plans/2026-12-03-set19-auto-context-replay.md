# Kế hoạch replay Set 19 tự nhận diện pha và góc nhìn

> Triển khai từng chặng theo skill Executing Plans hoặc Subagent-Driven Development. Dùng TDD cho hành vi mới và ghi kết quả kiểm tra vào handoff.

**Mục tiêu.** Chạy mua, roll và XP trong một luồng replay 1× qua nhiều round. Tự mở và đóng quyền phát gợi ý bằng bằng chứng hình ảnh của pha chuẩn bị và góc nhìn người chơi.

**Kiến trúc.** Bộ đọc hình theo frame gốc tạo quan sát pha và góc nhìn. Node áp dụng quan sát đó cùng đồng hồ PTS, watermark detector, phiên bản shop và các mốc thay đổi kinh tế/bench hiện có. Bộ quyết định và tiêu chí hợp lệ của các hành động tiếp tục được tái sử dụng.

**Công nghệ.** Python, Pillow, FFmpeg/FFprobe, Rust shop detector, Node.js, JSONL, unittest và Node test runner.

**Đặc tả nền.** [Replay chung hiện tại](../../handoffs/set19-combined-pilot.md). [Benchmark](../../handoffs/set19-replay-benchmark.md). [Holdout Set 19](../../handoffs/set19-vod-holdout.md).

## Ràng buộc chung

- Nhánh `codex/set19-auto-context-replay` tách từ `14549df38884b70d17ed5f8ab9aca8c62602d7c3`. Đọc `AGENTS.md` và quy tắc nhánh trước khi sửa.
- Phạm vi là replay VOD offline Set 19.1, ba hành động mua, roll và XP. Gác RAM, huấn luyện model và thêm hành động mới.
- Quyết định tại một mốc chỉ dùng ảnh và kết quả worker đã có tới mốc đó. Nhãn PTS và dữ liệu tương lai chỉ dùng để chấm sau chạy. Cấm dùng khoảng planning thủ công làm đầu vào khi chấm chế độ tự nhận diện.
- Pha và góc nhìn là hai quan sát riêng. Chỉ mở gợi ý khi cả `planning` và `self` có bằng chứng hiện tại. `combat`, `scouting`, `transition`, vùng che, tín hiệu xung đột và mất bằng chứng đều đóng quyền phát. Giữ trạng thái chưa biết khi ảnh không đủ.
- Chế độ thủ công với `--planning-clip` hoặc `planningWindows`, các pilot riêng, guard và fixture gốc tiếp tục chạy. Chế độ tự động là lựa chọn rõ ràng, không tự chuyển sang giả định thủ công.
- Giữ PTS nguồn và SHA-256 media. Giữ video, ảnh lớn và log thô ngoài Git. Commit riêng theo chặng và xác minh SHA trên origin khi bàn giao. Không merge `master`.

## Chặng 1. Khóa bộ nhãn và baseline

- [ ] Khôi phục và xác minh clip Un33d 70 giây ở 1:00:30–1:01:40. Dùng các clip Un33d ngắn, Scarra, k3soju hoặc Setsuko đang có để đối chiếu. Nếu tập hiện tại thiếu combat hoặc scouting rõ, lấy thêm một trích đoạn VOD công khai có mốc bắt đầu/kết thúc quan sát được.
- [ ] Ghi nguồn, hash, frame, time base, PTS và nhãn `phase`/`view` theo khoảng nửa mở. Gắn bằng chứng ảnh quanh từng chuyển cảnh. Có mẫu planning tự thân, combat, scouting, chuyển cảnh và HUD che hoặc mơ hồ. Kiểm tra frame đứng yên và frame chuyển tiếp ở FPS gốc. Chỉ xác nhận nhãn từ hình.
- [ ] Tách ảnh hiệu chỉnh khỏi nhóm chuyển cảnh đã chấm. Giữ ít nhất hai nguồn streamer trong phép đo, và ít nhất hai khoảng planning ở hai round đã xác minh trong replay dài hoặc các clip nối tiếp cùng trận. Ghi mọi nhóm thiếu minh chứng và thử nguồn khác trước khi chốt.
- [ ] Lưu nhãn và manifest gọn trong repo, kèm lệnh khôi phục media. Chạy baseline bộ hiện có để có số phủ trường HUD, độ trễ và mốc giao dịch.

## Chặng 2. Bộ đọc bối cảnh theo frame gốc

- [ ] Rà `scripts/detect-set19-shop.py`, `scripts/read-set19-vod-hud.py`, các profile HUD và ảnh nguồn. Chọn tín hiệu nhìn thấy có thể kiểm định. Stage/round, một nút HUD, bảng điểm hay việc đọc được vàng riêng lẻ chưa đủ chứng minh đang nhìn sân mình trong planning.
- [ ] Tạo module Python nhỏ cho pha/góc nhìn và profile khai báo vùng/bằng chứng cần đo. Tận dụng worker detector hiện tại nếu chi phí đọc hợp lý. Đưa `phase`, `view` và lý do/bằng chứng ngắn vào thông điệp đồng bộ theo PTS. Với profile thiếu dữ liệu, phát trạng thái chưa biết.
- [ ] Quy tắc thời gian có ưu tiên bảo thủ. Có thể xác nhận nhiều frame liên tiếp trước khi mở gợi ý. Đóng ngay ở frame đầu có tín hiệu không an toàn hoặc không đủ bằng chứng. Lưu mốc detector nhận biết và kiểm thử hai chiều khi vào lại planning.
- [ ] Test cấu trúc từ ảnh tổng hợp hoặc crop nhỏ được phép lưu: tự thân/planning đủ tín hiệu, HUD che, tín hiệu xung đột, tự thân/combat, quan sát đối thủ, ROI/layout lệch và mất tín hiệu giữa trận. Chạy trên nhãn giữ lại, báo tỷ lệ nhận đúng và tỷ lệ chưa biết theo từng lớp/nguồn.

## Chặng 3. Tích hợp với replay chung

- [ ] Thêm lựa chọn bối cảnh tự động vào `scripts/replay-set19-hud.js` và dùng lại `createHudCombinedDecider`. Thiết kế ràng buộc dữ liệu theo PTS để ảnh OCR cũ không phát gợi ý khi detector đã đóng ngữ cảnh ở frame mới hơn.
- [ ] Khi ngữ cảnh mất, thu hồi gợi ý đang hiện và ghi lý do cụ thể. Khi ngữ cảnh được xác nhận lại, loại mẫu chụp trước mốc mở. Đi qua kiểm tra shop, kinh tế và bench như hiện tại. Hết tuổi hoặc hết luồng vẫn dọn gợi ý và hàng đợi.
- [ ] Dùng test worker điều khiển thời điểm để pin tranh chấp detector/OCR: mẫu trước chuyển pha về sau, OCR về trước khi worker báo frame đã đến hạn, chuyển sang đối thủ với shop giống nhau, mở lại mà mẫu cũ còn chờ, và mất gói detector. Thêm test chế độ thủ công vẫn dùng thời hạn cũ.

## Chặng 4. Đo một lượt nhiều round và xử lý điểm nghẽn rõ ràng

- [ ] Chạy 1× ở stride 6 trên media 60 FPS. Tính phủ pha/góc nhìn, khung đủ kinh tế, XP, shop và bench, số gợi ý và bỏ qua theo loại cùng lý do. Báo p50/p95 ảnh→gợi ý và độ trễ thu hồi theo từng chuyển cảnh có nhãn.
- [ ] Chấm số gợi ý trong combat/scouting/chuyển cảnh, ngoài khoảng đã xác minh và số gợi ý dùng ảnh của ngữ cảnh cũ. Tách mốc chưa có nhãn. Báo thêm tỷ lệ mở trong các khoảng planning đã chấm để tránh đạt bằng cách bỏ qua mọi ảnh.
- [ ] Sau khi chốt guard bối cảnh, sửa tối đa một điểm nghẽn dữ liệu phát hiện rõ trong lượt đo, ưu tiên hiệu chỉnh profile bench hoặc HP theo layout nếu có bằng chứng. Đo trước/sau trên cùng clip. Giữ hành động không đủ dữ liệu ở trạng thái bỏ qua.
- [ ] Xác minh mua, roll và XP trên cùng đường tự động. Ưu tiên một clip có cả ba. Nếu ca thật cần nhiều clip, báo số mốc đạt của từng clip và giữ điều kiện chạy nhiều round riêng. Thứ tự policy là cấu hình thử nghiệm, chấm độ hợp lệ và độ mới độc lập với lựa chọn chiến thuật.

## Chặng 5. Hồi quy và bàn giao

- [ ] Chạy lại Varus, roll trả phí, roll miễn phí, Scarra và hai ca XP Un33d. Chạy `npm test`, `cargo test --locked --manifest-path rust/shop-change/Cargo.toml` và `python3 -m unittest discover -s scripts -p 'test*.py'`. Báo các lượt bỏ qua cùng lý do.
- [ ] Tiêu chí duyệt: 0 gợi ý tại các khoảng có nhãn combat/scouting/chuyển cảnh hoặc mất bằng chứng, 0 gợi ý cũ sau mốc đóng đã chấm, có gợi ý hợp lệ trong ít nhất hai khoảng planning thuộc hai round và có đủ kết quả kiểm chứng mua/roll/XP trong chế độ tự động. Mục tiêu vận hành là thu hồi trong hai frame nguồn sau mốc chuyển có bằng chứng. Nếu quá ngưỡng, ghi số thực tế và tiếp tục chẩn đoán trước khi đánh dấu đạt.
- [ ] Viết handoff gồm SHA, kiến trúc, nguồn, lệnh chạy lại, bảng trước/sau, độ bao phủ và các tình huống chưa kiểm chứng. Commit code, test, profile/nhãn gọn và báo cáo. Push nhánh riêng và xác minh SHA origin.
- [ ] Khi gặp blocker, thử nguồn khác hoặc chạy các bước độc lập. Giữ goal hoạt động khi vẫn còn tiến triển. Chỉ đánh dấu hoàn thành sau khi tự kiểm từng tiêu chí. Không thay video thật bằng kết quả tổng hợp khi báo phần đã xác minh.
