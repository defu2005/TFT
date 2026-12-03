# Kế hoạch scout và gợi ý xếp cờ Set 19

> Triển khai tuần tự theo từng chặng, giữ test và bằng chứng lặp lại được ở mỗi chặng.

**Mục tiêu.** Trên replay 1×, đọc được một thay đổi vị trí đã xác nhận giữa hai lần scout cùng đối thủ, rồi phát một gợi ý đổi ô cụ thể sau khi người chơi quay về sân mình trong pha chuẩn bị. Scout lại cùng bàn giữ im lặng nếu các dữ kiện đã biết vẫn giữ nguyên.

**Nền.** Commit `e8ffc387d1aa3147f2b150b916e2b5e504465439` trên `codex/set19-state-change-suggestions` đã phát gợi ý mới theo `stateRevision` từ HUD. `suggestionRefresh` chỉ gia hạn gợi ý đang hiện. Schema `tft.vod.input.v1` đã có `opponent_board`, `self.board`, tọa độ `row` và `col`, cùng bằng chứng và trạng thái quan sát. Reader hiện chưa xuất vị trí quân.

## Phạm vi và hợp đồng

- Chạy trên VOD Set 19, ưu tiên một tình huống hẹp với dữ kiện nhìn thấy trên màn hình. Gác RAM, model, thao tác tự động và triển khai trên máy chơi thật trong chặng này.
- Dùng SHA-256, frame và PTS nguồn. Nhãn chỉ vào bộ chấm. Giữ ảnh hiệu chỉnh ngoài tập chấm, giữ VOD và log lớn ngoài Git. Dùng mã trạng thái schema hiện có cho ô hoặc tướng bị che, và roster `partial` nếu cảnh chưa đủ bằng chứng. Không suy ra ô trống chỉ vì không thấy quân.
- Gợi ý xếp cờ được phát sau khi có bằng chứng self-view và planning, với dữ kiện sân mình hiện tại và một bàn đối thủ được chỉ rõ là quan sát gần nhất. Chỉ phát khi đủ bằng chứng cho lý do cụ thể. Giữ các guard và đường mua, roll, XP hiện có.
- Giữ cache cách ly theo trận và đối thủ, ghi thời điểm quan sát, hết hạn theo cửa sổ planning/round và loại kết quả worker trả muộn đã bị vượt qua. Dấu thời gian, độ tin cậy, ID crop, thứ tự mảng, và việc đọc lại cùng quân cùng ô không tự tạo thay đổi chiến thuật.

## Chặng 1. Tìm và khóa nguồn VOD

- [ ] Đọc `AGENTS.md`, `docs/agents/README.md` và [bàn giao replay](../../handoffs/set19-replay-readiness.md). Rà điểm scout Un33d khoảng frame 10962 của clip 190 giây và phần VOD kế tiếp. Đó là điểm bắt đầu tìm ảnh, chưa xác nhận có hai lượt quan sát cùng đối thủ. Thử một nguồn khác nếu thiếu.
- [ ] Chọn ca cùng đối thủ có quân đổi ô và một đối chứng scout lại cùng bàn. Ghi thêm đoạn quay về sân mình, một cảnh che hoặc hình chưa rõ, và nếu có sẵn một lần chuyển sang đối thủ khác. Khóa nhãn định danh đối thủ, danh tính quân, tọa độ và ảnh bằng chứng trước khi chấm.
- [ ] Cam kết manifest, nhãn, quy trình khôi phục nguồn và script kiểm PTS/hash. Dữ liệu tổng hợp giúp kiểm logic khi thiếu ca thật. Báo rõ ca VOD còn thiếu nếu đã thử nguồn khác.

## Chặng 2. Đọc bàn và chuẩn hóa tọa độ

- [ ] Xác định bàn đang nhìn và căn chỉnh vùng ô lục giác theo profile. Chuẩn hóa vị trí về tọa độ bảng của người sở hữu với `calibration_id`. Kiểm chiều hai sân, vị trí gần biên, thay đổi crop và trường hợp camera chưa ổn định.
- [ ] Đọc tối thiểu các ô và quân cần cho ca thật. Ghi owner, champion ID và vị trí khi có bằng chứng. Tách kết quả của bộ đọc khỏi ground truth. Ảnh có tooltip, animation hoặc nhiều quân trùng ID cần nhánh abstain khi đối chiếu danh tính chưa chắc.
- [ ] Kiểm schema `schemas/tft.vod.input.v1.schema.json` với fixture đã khóa. Báo số mẫu có kết quả và số đúng theo owner, unit và ô.

## Chặng 3. Tích hợp thay đổi chiến thuật

- [ ] Đọc `scripts/replay-set19-hud.js` tại luồng `observeContext` và `observedGameFacts`. Thiết kế luồng nhận quan sát scout ngay khi đang scout, với PTS và bằng chứng riêng. Gating phát lời khuyên vẫn áp dụng khi quay về sân mình. Tái sử dụng cơ chế revision hiện có để một thay đổi đã xác nhận chỉ được tính một lần.
- [ ] So sánh những dữ kiện quan sát được của cùng đối thủ. Chỉ ghi nhận di chuyển khi dữ kiện liên kết được quân và vị trí cũ/mới. Ô chuyển sang chưa biết rồi hiện lại không được coi là di chuyển. Bàn thiếu dữ kiện vẫn được ghi theo schema mà không suy ra quân đã rời ô.
- [ ] Kiểm thử scout trùng, đổi một ô, đổi đối thủ, trùng champion ID, dữ kiện quá hạn, worker trả sau lần scout mới, và mất pha planning. Kiểm bảo toàn hành động kinh tế và xử lý mẫu OCR trước mốc mở lại.

## Chặng 4. Gợi ý một lần đổi ô có bằng chứng

- [ ] Dùng một luật hẹp có thể kiểm từ dữ kiện nhìn thấy. Đầu ra chỉ rõ quân sân mình, ô nguồn, ô đích trống đã xác nhận, đối thủ được tham chiếu, lý do và PTS bằng chứng. Nêu rõ nếu kết luận chỉ áp dụng khi gặp đối thủ vừa scout. Không giả định đối thủ chắc chắn là người gặp ở round sau.
- [ ] Kiểm một ca có gợi ý và các ca ô đích bận, mất nhận diện quân mình, không chắc góc nhìn, dữ kiện đối thủ hết hạn. Một revision có tối đa một gợi ý mới; cùng ảnh được đọc lại chỉ có thể làm mới lời khuyên đang hiện.

## Chặng 5. Kiểm chứng và bàn giao

- [ ] Chạy replay 1×. Báo số lần nhận đổi ô đúng/sai, số gợi ý theo revision, lần bỏ và lý do, p50/p95 từ mốc nhìn thấy thay đổi đến lúc nhận, và từ mốc quay về sân đủ điều kiện đến lúc gợi ý.
- [ ] Đạt ca đầu cuối trên VOD thật có đủ bằng chứng. Có 0 revision sai ở ca scout trùng, 0 gợi ý đang scout hoặc ngoài planning đã chấm, và 0 gợi ý dựa vào dữ kiện bị vượt qua. Có đúng một gợi ý vị trí mới trong đoạn đổi ô đã khóa, trừ khi dữ kiện khác thực sự đổi và được báo riêng.
- [ ] Chạy `npm test`, `python3 -m unittest discover -s scripts -p 'test*.py'`, và Rust suite nếu chạm detector. Đối chiếu hồi quy mua Varus, roll miễn phí, roll 2 vàng, và tối thiểu một ca XP. Ghi lệnh chạy, SHA, dữ liệu còn thiếu và giới hạn ca chấm.
- [ ] Commit theo chặng trên nhánh riêng `codex/set19-scout-positioning`. Push và xác minh HEAD trên origin. Bàn giao bằng commit và file báo cáo. Chỉ coi ca đầu cuối là hoàn thành khi replay thật đã xác minh. Giữ nhánh để duyệt tích hợp.
