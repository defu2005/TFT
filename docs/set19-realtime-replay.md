# Replay realtime nội bộ Set 19

Luồng dev nhận file chú thích `tft.vod.input.v1` và phát gợi ý JSONL theo PTS ở tốc độ 1×. Lớp replay dùng engine quyết định hiện có. Các gợi ý là một thao tác mỗi lần, gồm mua một tướng, roll một lượt hoặc mua XP một lần.

## Chạy thử

```bash
node scripts/replay-set19-realtime.js --demo
```

Demo tổng hợp phát lần lượt gợi ý mua ô 1, roll một lượt và mua XP. Dùng `--speed 0` để chạy qua các mốc ngay khi kiểm thử. Demo dùng bảng odds dựng sẵn để kiểm luồng. Khả năng phân tích Set 19 thật cần hồ sơ patch đã đối chiếu và video có chú thích.

```bash
node scripts/replay-set19-realtime.js --input input.json --config config.json --max-age-ms 250
```

- `input.json` theo [schema đầu vào VOD](vod-input-schema.md). Set, patch, view, phase và trạng thái kinh tế cần có chứng cứ. Đối chiếu file với media và schema ở khâu chuẩn bị trước khi phát.
- `config.json` cần `set: "19"`, `patch`, `dataKind` khớp input, `profile` theo định dạng `profileFile.js` với bảng odds, pool, số tướng theo bậc và một mục patch trùng khớp. Lấy mẫu hình dạng từ `config` trong `src/data/fixtures/set19-replay.demo.json`.
- `priorities` là ánh xạ ID tướng sang điểm ưu tiên do người review chọn. Mua cần giá mua nhìn thấy, bậc shop, ID và board/bench đã đọc đủ. Giá và bậc độc lập.
- `rollContext` là ánh xạ ID snapshot sang giả định roll cụ thể của mốc. Trường `mode: "ordinary"` chỉ dùng khi cấu hình đang kiểm tra shop thường. `copiesLeft` và `champsAtCost` là giả định của người review, hiện rõ trong đầu ra. Shop có ô hoặc offer chưa xác định sẽ bỏ gợi ý roll. Cơ chế Unlockables vẫn cần được mô hình hóa.
- Mua XP dùng lượng XP còn thiếu đã quan sát. Ở patch 19.1, cấp 7 cần thấy ngưỡng 60 XP. Cấp khuyên mua do heuristic hiện tại của engine chọn.
- `suggestion` thay gợi ý trước và có `validUntilMediaMs`, theo đồng hồ clip. `invalidate` thu hồi gợi ý khi hết hạn hoặc có event thay đổi trạng thái. `abstain` thay gợi ý cũ và giải thích trường dữ liệu hoặc hành động chưa đủ điều kiện. Mặc định một gợi ý có tuổi tối đa 250 ms theo đồng hồ clip.
- Engine chỉ nhận snapshot hiện tại và bằng chứng đúng frame. Bằng chứng xác minh set/patch có thể đến từ tham chiếu hoặc frame đã xuất hiện. Sự kiện đã gắn nhãn dùng mốc nhìn thấy để thu hồi, chỉ mang loại thay đổi và timestamp vào replay. Nhãn mua thật và kết quả sau hành động nằm ngoài dữ liệu engine chấm.

Mốc kế tiếp là đo từ frame đọc bằng chứng tới gợi ý trên một clip rolldown Set 19 thật. Cần video gốc, nhãn đúng PTS và cấu hình đã đối chiếu để đo độ phủ và độ trễ toàn tuyến. Demo hiện đo thời điểm phát JSONL từ chú thích có sẵn.
