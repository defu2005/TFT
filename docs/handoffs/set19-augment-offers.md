# Lựa chọn lõi Set 19 từ VOD

Bộ dữ liệu thêm trường tùy chọn `self.augment_offer` vào hợp đồng VOD. Khi đọc được bảng lựa chọn, trường chứa đúng ba ô từ trái sang phải. Mỗi ô có quan sát tên lõi và trạng thái nút reroll riêng. `false` nghĩa là nút đã được quan sát ở trạng thái không dùng được. Ô chưa đọc được giữ trạng thái thiếu quan sát. Khi bảng tạm ẩn hoặc đang tan sau khi chọn, toàn bộ offer có `value: null` với lý do. Các lõi đã sở hữu tiếp tục nằm ở `self.augments`. Sự kiện có `details.augment_slot` tùy chọn, đánh số 1–3.

[Fixture k3soju](../../src/data/fixtures/set19-holdout-k3soju-augments/input.json) dùng clip gốc 1080p60 đã khóa cho replay, round 4-2. Tên ghi theo chữ trên màn hình. ID danh mục để trống. [Nguồn k3soju](https://www.twitch.tv/videos/2947165302?t=11m42s)

| Frame khóa | Ô trái / giữa / phải | Reroll còn dùng theo ô |
| --- | --- | --- |
| 900 | Soul Awakening / Commerce Core / Call To Chaos | Có / Có / Có |
| 1110 | Soul Awakening / Sword Overflow / Call To Chaos | Có / Hết / Có |
| 1170 | Belt Overflow / Sword Overflow / Call To Chaos | Hết / Hết / Có |
| 1320 | Bảng tạm ẩn khi người chơi xem sân | Chưa quan sát |
| 1380 | Belt Overflow / Sword Overflow / Call To Chaos | Hết / Hết / Có |
| 1440, 1620 | Belt Overflow / Sword Overflow / Mad Science | Hết / Hết / Hết |
| 1650 | Thẻ Sword Overflow ở giữa đang tan và biểu tượng tương ứng đã thêm vào hàng lõi | Chưa quan sát |
| 1800 | Về planning, shop hiện trở lại | Ngoài ngữ cảnh chọn lõi |

Ba lần reroll và một lần chọn được gắn nhãn theo khoảng giữa hai frame có bằng chứng. Nhãn không xác định thời điểm nhấn nút. Fixture kiểm hợp đồng dữ kiện trước quyết định. Đọc offer tự động, xếp hạng lựa chọn và gợi ý lõi trong trận vẫn là các bước riêng.

## Tái tạo

Đặt clip `k3soju-long.ts` với hash đã khóa trong `input.json` vào một thư mục tạm. Python và FFmpeg 7.1.5 xác minh hash clip, PTS và 9 ảnh PNG.

```bash
python3 - "$run" <<'PY'
from pathlib import Path
import runpy
import sys

tool = runpy.run_path("docs/validation/set19-vod-holdout.py")
fixture = Path("src/data/fixtures/set19-holdout-k3soju-augments")
record, plan = tool["load"](fixture)
tool["evidence"](record, plan, Path(sys.argv[1]))
PY
python3 -m unittest discover -s scripts -p test_set19_augment_offers.py
```

## Bộ đọc theo profile

`scripts/read-set19-augment-offers.py` đọc ảnh PNG gốc đã trích. Lệnh kiểm lại hash từng ảnh rồi xuất JSONL có frame, PTS, time base, quan sát và thời gian nhận dạng. Bộ đọc dùng hai vùng để xác nhận bảng đang mở và nhận diện độc lập thẻ và nút reroll của từng ô. Không khớp profile hoặc hình mơ hồ giữ `untested`. Lệnh có thể trả trạng thái bảng chưa xác nhận khi clip cho thấy bảng tạm ẩn hoặc kết thúc.

```bash
python3 scripts/read-set19-augment-offers.py \
  --profile scripts/hud-campaign/k3soju-2947165302-augment-offers.json \
  --fixture src/data/fixtures/set19-holdout-k3soju-augments/input.json \
  --frames "$run/k3soju-long/evidence" \
  --score "$run/augment-score.json" > "$run/augment-observations.jsonl"
```

Mẫu hiệu chỉnh là frame 930, 1120, 1195 và 1480. Khi lượt chấm đầu bỏ sót frame 900 do nền tiêu đề lúc mở bảng khác, tôi bổ sung chữ ký tiêu đề từ frame hiệu chỉnh 930. Không ảnh chấm nào được dùng làm chữ ký. Kết quả cuối khớp 9/9 mốc hiện hoặc ẩn bảng, 18/18 danh tính lõi và 18/18 trạng thái reroll. Mốc 1320, 1650 và 1800 không xuất lựa chọn. Trên 9 ảnh này, thời gian nhận dạng sau khi tải PNG có trung vị 0,67 ms và tối đa 0,94 ms. Phép đo không gồm giải mã, kiểm hash hoặc capture.

Profile chỉ có chữ ký của sáu lõi và bố cục trong clip này. Cần kiểm trên clip khác và ở kích thước game đích trước khi dùng để phát gợi ý. Luồng realtime vẫn dùng guard kinh tế hiện có.

Chạy nguyên profile trên một ảnh Un33d khác VOD, frame 5274, PTS 3781933000 với time base 1/1000000. Bộ đọc nhận bảng đang mở, đúng Belt Overflow và ba nút còn dùng được. Hai lõi ngoài profile, Golden Gamble++ và Pyramid Scheme, được giữ `untested`. Đây là một phép thử chuyển nguồn với một ảnh.

## Ghi quan sát lõi trong replay và capture

Thêm `--augment-profile scripts/hud-campaign/k3soju-2947165302-augment-offers.json` vào lệnh `replay-set19-hud.js` có `--combined-pilot --auto-context`. Dùng cùng cờ cho `--video`, `--screen-primary` hoặc `--screen-display`. Profile yêu cầu đúng kích thước ảnh. Trace phát `augmentObservation` theo từng slot thời gian của detector, kèm frame, PTS, time base và `augmentOffer`. Mẫu mất capture hoặc lúc kết thúc phiên phát quan sát chưa biết. Quan sát đọc được bảng chọn lõi buộc bộ đọc kinh tế đóng và xác nhận lại ngữ cảnh sau đó. Trace này cung cấp dữ kiện để chấm, chưa phát gợi ý chọn lõi.

```bash
ffmpeg -nostdin -v error -copyts -i "$run/k3soju-long.ts" -map 0:v:0 \
  -c copy -frames:v 1980 -muxdelay 0 -mpegts_copyts 1 "$run/window.ts"
node scripts/replay-set19-hud.js --video "$run/window.ts" \
  --profile scripts/hud-campaign/k3soju-2947165302-set19-holdout.json \
  --augment-profile scripts/hud-campaign/k3soju-2947165302-augment-offers.json \
  --config src/data/fixtures/set19-live-game2/auto-context-config.json \
  --combined-pilot --auto-context --stride 6 --max-age-ms 450 > "$run/replay.jsonl"
```

Lượt replay xuất 1.980 bản ghi ngữ cảnh và 1.980 quan sát lõi. Chín mốc khớp PTS và giá trị đã khóa. Trong đoạn frame 900–1650, guard kinh tế mở 0 frame và phát 0 gợi ý. Ở frame 1800, guard đã mở lại sau khi về planning.

Lượt capture màn hình chính trên Xorg dummy dùng cùng clip, bắt đầu phát ở giây 14, 15 Hz trong 18 giây. Thu ảnh 269/270 slot, có 152 frame xác nhận bảng chọn lõi và 0 gợi ý kinh tế khi bảng được xác nhận. Log đủ 271 quan sát tính cả slot kết thúc, khi offer được trả về chưa biết. Sáu gợi ý XP xuất hiện ngoài bảng, bộ chấm không phát hiện gợi ý sai ngữ cảnh hoặc sau khi dừng capture.

## Kiểm tập hành động ứng viên

`src/engine/augmentCandidates.js` xác nhận hai bản ghi quan sát và ngữ cảnh có cùng frame, PTS và time base. Cần bảng lõi được xác nhận ở bàn mình. Một lựa chọn cần danh tính đọc được từ ảnh đó. Ứng viên reroll còn cần nút ở trạng thái dùng được, cùng bằng chứng. Hàm tạo tập ứng viên cho bước xếp hạng sau và không được gọi bởi giao diện gợi ý.

```bash
node scripts/evaluate-augment-candidates.js \
  --fixture src/data/fixtures/set19-holdout-k3soju-augments/input.json \
  --trace "$run/replay.jsonl"
```

Trace k3soju có đủ **4/4** thao tác đã gắn nhãn trong các tập ứng viên trước hành động. Toàn bộ tập ứng viên khớp nhãn ở **6/6** mốc bảng hiện. Số hành động tại các mốc trước ba lần reroll và trước khi chọn lần lượt là 6, 5, 4 và 3. Bảng tạm ẩn, đang tan và đã đóng có **0 ứng viên** ở cả ba mốc. Kết quả đo độ phủ hành động theo dữ kiện nhìn thấy. Chất lượng xếp hạng và lựa chọn tối ưu vẫn chưa được đo.
