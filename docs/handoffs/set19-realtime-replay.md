# Bàn giao engine replay Set 19

- Nhánh `codex/set19-realtime-replay`
- Agent Codex
- Ngày 2026-12-02
- Trạng thái đã kiểm chứng hành động trên dữ liệu tổng hợp. Chờ fixture VOD Set 19 thật để tích hợp.

## Kết quả kiểm thử

- `npm test` đạt 195/195. Các ca replay kiểm tra đúng ô mua và ngưỡng vàng, nâng sao khi bench đầy, thu hồi gợi ý khi shop đổi, chặn roll khi giá một offer chưa đọc được và ngưỡng 60 XP ở cấp 7 patch 19.1.
- Ca HP chưa đọc được tái hiện lỗi trên `3c76e17`: engine coi `null` là 0, bỏ mức dự trữ vàng và gợi ý roll ở 10 vàng. Engine hiện chỉ áp dụng chế độ roll khẩn cấp với HP đọc được. Replay bỏ qua snapshot thiếu HP với lý do `economy_unobserved`.
- Ca giá chưa đọc được tái hiện lỗi trên `a921abf`. Offer bị bỏ khỏi shop khi đưa vào engine nhưng shop vẫn được đánh dấu là đã đọc đủ. Replay hiện chỉ cho phép roll khi toàn bộ shop đã đọc đủ. Ca này dùng giả định shop thường.
- `node scripts/replay-set19-realtime.js --demo` chạy 1×. Ba snapshot tổng hợp phát lần lượt mua, roll và mua XP. `npm run bench` hoàn thành 200.000 quyết định trên dữ liệu mô phỏng.

## Đánh giá chiến thuật

Giữ điểm chiến thuật hiện tại làm mốc. Engine dùng cấp mục tiêu theo stage và mức vàng tối thiểu khi chấm mua XP. Số XP còn thiếu chỉ dùng ở replay để kiểm tra và hiển thị. Các ca XP 52/60 và 0/60 ở cùng cấp 7, stage 4 và 54 vàng có thể cùng gợi ý mua XP dù số lượt mua để lên cấp khác nhau đáng kể. Cần các snapshot có nhãn và lý do để định lượng giá trị của một lượt mua XP trong từng tình huống.

## Tích hợp với job VOD

Job VOD dùng schema `tft.vod.input.v1`, giữ PTS gốc và làm trên nhánh riêng. Nhánh này cung cấp đường chạy replay và các ca tổng hợp. Khi có clip thật, cần đối chiếu patch, hồ sơ odds, độ phủ bằng chứng theo frame và gợi ý phát ra tại đúng thời điểm quan sát. Nhãn hành động streamer dùng khi đánh giá, tách khỏi trạng thái đưa vào engine.

Ca ứng viên đầu tiên là [Kiyoon, Twitch VOD 2940354550, 10:00–10:40](https://www.twitch.tv/videos/2940354550?t=10m00s). Báo cáo VOD Factory ghi ba lần mua trong khoảng 10:10–10:10.367, theo thời điểm nhìn thấy thay đổi. Repo giữ manifest và nhãn, còn clip gốc và ảnh bằng chứng nằm ngoài Git. Workspace hiện không tải trực tiếp được từ Twitch hoặc YouTube do proxy trả 403. Cần clip gốc hoặc một file gameplay Set 19 có thể đọc được để đối chiếu bench, board, shop và timestamp trước khi tạo fixture thật. Nếu dùng clip PBE, ghi patch theo bằng chứng của clip.

```bash
node scripts/replay-set19-realtime.js --input input.json --config config.json
```
