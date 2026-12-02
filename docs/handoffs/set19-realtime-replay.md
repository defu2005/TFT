# Bàn giao engine replay Set 19

- Nhánh `codex/set19-realtime-replay`
- Agent Codex
- Ngày 2026-12-02
- Trạng thái đã kiểm chứng hành động trên dữ liệu tổng hợp. Chờ fixture VOD Set 19 thật để tích hợp.

## Kết quả kiểm thử

- `npm test` đạt 193/193. Năm ca bổ sung kiểm tra đúng ô mua và ngưỡng vàng, nâng sao khi bench đầy, thu hồi gợi ý khi shop đổi, chặn roll khi giá một offer chưa đọc được và ngưỡng 60 XP ở cấp 7 patch 19.1.
- Ca giá chưa đọc được tái hiện lỗi trên `a921abf`. Offer bị bỏ khỏi shop khi đưa vào engine nhưng shop vẫn được đánh dấu là đã đọc đủ. Replay hiện chỉ cho phép roll khi toàn bộ shop đã đọc đủ. Ca này dùng giả định shop thường.
- `node scripts/replay-set19-realtime.js --demo` chạy 1×. Ba snapshot tổng hợp phát lần lượt mua, roll và mua XP. `npm run bench` hoàn thành 200.000 quyết định trên dữ liệu mô phỏng.

## Đánh giá chiến thuật

Giữ điểm chiến thuật hiện tại làm mốc. Engine dùng cấp mục tiêu theo stage và mức vàng tối thiểu khi chấm mua XP. Số XP còn thiếu chỉ dùng ở replay để kiểm tra và hiển thị. Các ca XP 52/60 và 0/60 ở cùng cấp 7, stage 4 và 54 vàng có thể cùng gợi ý mua XP dù số lượt mua để lên cấp khác nhau đáng kể. Cần các snapshot có nhãn và lý do để định lượng giá trị của một lượt mua XP trong từng tình huống.

## Tích hợp với job VOD

Job VOD dùng schema `tft.vod.input.v1`, giữ PTS gốc và làm trên nhánh riêng. Nhánh này cung cấp đường chạy replay và các ca tổng hợp. Khi có clip thật, cần đối chiếu patch, hồ sơ odds, độ phủ bằng chứng theo frame và gợi ý phát ra tại đúng thời điểm quan sát. Nhãn hành động streamer dùng khi đánh giá, tách khỏi trạng thái đưa vào engine.

```bash
node scripts/replay-set19-realtime.js --input input.json --config config.json
```
