# Bàn giao engine replay Set 19

- Nhánh `codex/set19-realtime-replay`
- Agent Codex
- Ngày 2026-12-02
- Trạng thái replay 1× đã gợi ý mua Varus, mua XP và roll 2 vàng trên snapshot gắn nhãn từ VOD thật. Giao dịch XP và roll 2 vàng đã thu hồi gợi ý đang hiệu lực. Ca roll 0 vàng mới xác nhận nhãn.
- Clip roll có đường chạy 1× từ video qua OCR Set 19.1 tới engine. Hai snapshot có nhãn khớp đủ bảy trường HUD và 10/10 ô shop. Kịch bản khai báo bench còn chỗ, pha chuẩn bị và góc nhìn chính. Nhãn giao dịch chỉ dùng khi đối chiếu.

## Kết quả kiểm thử

- `npm test` đạt 209/209. Có ca hồi quy roll với bench đã kiểm kê và ca báo cáo đúng giao dịch đang khớp gợi ý trên fixture thật. Bộ kiểm thử vẫn phân biệt giá roll chưa biết với giá 0 vàng và so sánh mức dự trữ XP trong hai trận.
- Sau khi nối HUD Set 19, `npm test` đạt 210/210. Kiểm thử Python có 16 đạt và 5 bỏ qua vì thiếu gói ảnh Set 18. Clip 4, 7,5, 10 và 15 Hz chạy đủ số mẫu. Đường 10 Hz ghi nhận một kết quả từ shop cũ đến sau giao dịch. [Phép đo và lệnh chạy](../set19-realtime-replay.md#từ-video-đến-gợi-ý-roll-ở-tốc-độ-1)
- Ca HP chưa đọc được tái hiện lỗi trên `3c76e17`: engine coi `null` là 0, bỏ mức dự trữ vàng và gợi ý roll ở 10 vàng. Engine hiện chỉ áp dụng chế độ roll khẩn cấp với HP đọc được. Replay bỏ qua snapshot thiếu HP với lý do `economy_unobserved`.
- Ca giá chưa đọc được tái hiện lỗi trên `a921abf`. Offer bị bỏ khỏi shop khi đưa vào engine nhưng shop vẫn được đánh dấu là đã đọc đủ. Replay hiện chỉ cho phép roll khi toàn bộ shop đã đọc đủ. Ca này dùng giả định shop thường.
- `node scripts/replay-set19-realtime.js --demo` chạy 1×. Ba snapshot tổng hợp phát lần lượt mua, roll và mua XP. `npm run bench` hoàn thành 200.000 quyết định trên dữ liệu mô phỏng.

## Đánh giá chiến thuật

Giữ đường ngưỡng 50 vàng làm mốc. Thử chính sách `levelUpReserveGold` trong replay để xét ngân sách lên cấp kế tiếp từ XP quan sát được. Trên fixture Un33d có 8 snapshot, mức 20 vàng tăng từ 5 lên 7 gợi ý XP, cả hai gợi ý bổ sung được thu hồi bởi giao dịch khi còn hiệu lực. Số vàng dự kiến sau khi lên cấp là 23 ở mọi mốc có gợi ý. Chưa có tập kiểm định độc lập để chọn mức dự trữ phù hợp.

## Tích hợp với job VOD

Job VOD dùng schema `tft.vod.input.v1`, giữ PTS gốc và làm trên nhánh riêng. Nhánh này cung cấp đường chạy replay và các ca tổng hợp. Khi có clip thật, cần đối chiếu patch, hồ sơ odds, độ phủ bằng chứng theo frame và gợi ý phát ra tại đúng thời điểm quan sát. Nhãn hành động streamer dùng khi đánh giá, tách khỏi trạng thái đưa vào engine.

- [Kiyoon PBE, Twitch 2940354550, 10:00–10:40](https://www.twitch.tv/videos/2940354550?t=10m00s). Đã tải clip, quét 2.402 frame và kiểm tra ba giao dịch Qiyana, Lux, Katarina. Replay 1× phát ba tín hiệu thu hồi. Build PBE chưa xác minh nên không phát gợi ý.
- [Un33d live, Twitch 2946880569, khoảng 09:40–09:50](https://www.twitch.tv/videos/2946880569?t=9m40s). Settings lúc khoảng 09:00 trong cùng trận hiển thị `rls-19.1.0.6056524.Set19.S`. Quét đủ 600 frame 1080p60 của segment. Stage 1-4, frame 553 nhìn thấy Varus ở ô 1 với giá 1 vàng. Ở frame 554 (PTS 653266000, time base 1/1000000), ô trống đi, vàng giảm 2 → 1 và một Varus xuất hiện trên bench. Mốc theo playlist xấp xỉ 09:49,233.
- [Fixture Un33d](../../src/data/fixtures/set19-live-varus/input.json) có bằng chứng 8 quân 1 sao ở frame 500. Với bench còn chỗ, tổng tối đa dưới 9 bản ngay cả khi mọi quân chưa xác định đều là Varus. Replay 1× gợi ý mua ở frame 500, thu hồi ở frame 514 khi tooltip hiện sau 233 ms, rồi phát tín hiệu `buy` ở frame 554. Config đặt ưu tiên Varus để thử đường mua và chỉ có odds cấp 1–3. Clip, log và ảnh nằm ngoài Git trong `/workspace/scratch/tft-set19-live.7sguVg/`.

- [Fixture XP](../../src/data/fixtures/set19-live-xp/input.json) từ cùng trận, stage 4-1. Replay thu hồi năm gợi ý còn hiệu lực tại frame 337, 348, 359, 373, 447. Un33d mua sáu lượt tiếp theo sau khi vàng giảm dưới 50. Bảng HUD xác nhận có thể lên cấp với 27 vàng và 58/60 XP, còn engine vẫn bỏ qua theo ngưỡng vàng hiện tại. Media và ảnh đối chiếu XP lưu ngoài Git tại `/workspace/scratch/tft-set19-live.7sguVg/`.

Đã bổ sung [trận thứ hai](../../src/data/fixtures/set19-live-game2/input.json) và [roll thường trận đầu](../../src/data/fixtures/set19-live-roll/input.json). Hai trận có ID khác nhau, ba clip từ trận đầu dùng chung ID. Chạy `--summary` để phân biệt giao dịch ghi nhận với giao dịch khớp gợi ý đang hiệu lực. Mức dự trữ 20 vàng khớp 7/7 lần mua XP ở trận thứ hai, còn ngưỡng 50 khớp 4/7. Cả hai trận cùng người chơi và buổi phát.

Ca mua tướng vẫn cần thấy đủ roster ngay trước giao dịch để kiểm chứng thu hồi bởi chính lượt mua. Ca roll 2 vàng dùng `config.json` cùng thư mục fixture, ưu tiên thử Ekko dựa trên True Damage 5 trước roll, với pool theo giả định có ghi trong đầu ra. Gợi ý ở frame 300, giao dịch ở frame 308. Giá nút roll đã có hợp đồng đầu vào riêng, giữ được giá 0 vàng.

Profile HUD hiện chỉ hiệu chỉnh trên VOD Un33d. Bước kế tiếp là phát hiện shop đổi giữa hai lượt OCR và kiểm tra các ROI trên VOD người chơi khác. Hai công việc có thể chạy song song trên nhánh riêng. [Kết quả và lệnh chạy](../set19-realtime-replay.md#thử-bộ-đọc-hud-trên-set-19)

```bash
node scripts/replay-set19-realtime.js --input input.json --config config.json
```
