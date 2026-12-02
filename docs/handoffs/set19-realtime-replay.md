# Bàn giao engine replay Set 19

- Nhánh `codex/set19-realtime-replay`
- Agent Codex
- Ngày 2026-12-02
- Trạng thái replay 1× đã gợi ý mua Varus và mua XP trên VOD thật. Đã xác minh giao dịch XP thu hồi gợi ý đang còn hiệu lực.

## Kết quả kiểm thử

- `npm test` đạt 199/199. Thêm hồi quy trên fixture thật cho năm lượt hủy gợi ý mua XP đang hiệu lực. Bộ cũ kiểm tra đúng ô mua và ngưỡng vàng, nâng sao khi bench đầy, dữ liệu roster chưa đọc đủ, thu hồi gợi ý khi shop đổi, chặn roll khi giá một offer chưa đọc được và ngưỡng 60 XP ở cấp 7 patch 19.1.
- Ca HP chưa đọc được tái hiện lỗi trên `3c76e17`: engine coi `null` là 0, bỏ mức dự trữ vàng và gợi ý roll ở 10 vàng. Engine hiện chỉ áp dụng chế độ roll khẩn cấp với HP đọc được. Replay bỏ qua snapshot thiếu HP với lý do `economy_unobserved`.
- Ca giá chưa đọc được tái hiện lỗi trên `a921abf`. Offer bị bỏ khỏi shop khi đưa vào engine nhưng shop vẫn được đánh dấu là đã đọc đủ. Replay hiện chỉ cho phép roll khi toàn bộ shop đã đọc đủ. Ca này dùng giả định shop thường.
- `node scripts/replay-set19-realtime.js --demo` chạy 1×. Ba snapshot tổng hợp phát lần lượt mua, roll và mua XP. `npm run bench` hoàn thành 200.000 quyết định trên dữ liệu mô phỏng.

## Đánh giá chiến thuật

Giữ điểm chiến thuật hiện tại làm mốc. Engine dùng cấp mục tiêu theo stage và mức vàng tối thiểu khi chấm mua XP. Số XP còn thiếu chỉ dùng ở replay để kiểm tra và hiển thị. Các ca XP 52/60 và 0/60 ở cùng cấp 7, stage 4 và 54 vàng có thể cùng gợi ý mua XP dù số lượt mua để lên cấp khác nhau đáng kể. Cần các snapshot có nhãn và lý do để định lượng giá trị của một lượt mua XP trong từng tình huống.

## Tích hợp với job VOD

Job VOD dùng schema `tft.vod.input.v1`, giữ PTS gốc và làm trên nhánh riêng. Nhánh này cung cấp đường chạy replay và các ca tổng hợp. Khi có clip thật, cần đối chiếu patch, hồ sơ odds, độ phủ bằng chứng theo frame và gợi ý phát ra tại đúng thời điểm quan sát. Nhãn hành động streamer dùng khi đánh giá, tách khỏi trạng thái đưa vào engine.

- [Kiyoon PBE, Twitch 2940354550, 10:00–10:40](https://www.twitch.tv/videos/2940354550?t=10m00s). Đã tải clip, quét 2.402 frame và kiểm tra ba giao dịch Qiyana, Lux, Katarina. Replay 1× phát ba tín hiệu thu hồi. Build PBE chưa xác minh nên không phát gợi ý.
- [Un33d live, Twitch 2946880569, khoảng 09:40–09:50](https://www.twitch.tv/videos/2946880569?t=9m40s). Settings lúc khoảng 09:00 trong cùng trận hiển thị `rls-19.1.0.6056524.Set19.S`. Quét đủ 600 frame 1080p60 của segment. Stage 1-4, frame 553 nhìn thấy Varus ở ô 1 với giá 1 vàng. Ở frame 554 (PTS 653266000, time base 1/1000000), ô trống đi, vàng giảm 2 → 1 và một Varus xuất hiện trên bench. Mốc theo playlist xấp xỉ 09:49,233.
- [Fixture Un33d](../../src/data/fixtures/set19-live-varus/input.json) có bằng chứng 8 quân 1 sao ở frame 500. Với bench còn chỗ, tổng tối đa dưới 9 bản ngay cả khi mọi quân chưa xác định đều là Varus. Replay 1× gợi ý mua ở frame 500, thu hồi ở frame 514 khi tooltip hiện sau 233 ms, rồi phát tín hiệu `buy` ở frame 554. Config đặt ưu tiên Varus để thử đường mua và chỉ có odds cấp 1–3. Clip, log và ảnh nằm ngoài Git trong `/workspace/scratch/tft-set19-live.7sguVg/`.

- [Fixture XP](../../src/data/fixtures/set19-live-xp/input.json) từ cùng trận, stage 4-1. Replay thu hồi năm gợi ý còn hiệu lực tại frame 337, 348, 359, 373, 447. Un33d mua sáu lượt tiếp theo sau khi vàng giảm dưới 50. Bảng HUD xác nhận có thể lên cấp với 27 vàng và 58/60 XP, còn engine vẫn bỏ qua theo ngưỡng vàng hiện tại. Media và ảnh đối chiếu XP lưu ngoài Git tại `/workspace/scratch/tft-set19-live.7sguVg/`.

Ca mua tướng vẫn cần đảm bảo thấy đủ board và bench trong 250 ms trước lần mua để kiểm chứng một gợi ý đang hiệu lực bị thu hồi bởi giao dịch mua tướng. Ca XP đã chỉ ra mốc cần đánh giá cho chính sách lên cấp. Ca roll vẫn cần dữ liệu thật riêng.

```bash
node scripts/replay-set19-realtime.js --input input.json --config config.json
```
