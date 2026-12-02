# Replay Set 19 tự xác minh pha và góc nhìn

Chế độ `--combined-pilot --auto-context` dùng frame gốc của worker dò shop để nhận diện pha và góc nhìn. Profile tìm hình chỉ báo số tướng trên sân, hai vùng đặc trưng của arena và chữ Buy XP. Các cụm bằng chứng dương phải khớp trong hai frame liên tiếp. Một frame thiếu bằng chứng, có dấu hiệu portal, màn chọn lõi, nút quay về hoặc banner giao tranh sẽ đóng quyền phát. Các pha chưa định danh được ghi là `unknown`. Replay thủ công tiếp tục dùng `--planning-clip` hoặc `planningWindows`.

Mỗi quan sát ghi PTS, time base, pha, góc nhìn, bằng chứng và lý do. Node thu hồi gợi ý khi ngữ cảnh đóng hoặc luồng detector quá hạn. Lúc mở lại, ảnh OCR phải có PTS từ frame mở trở đi. Các kiểm tra shop, vàng, XP và bench tiếp tục áp dụng. Với ô bench thứ hai đã hiệu chỉnh, reader và detector chọn ô đầu tiên có chữ ký hợp lệ theo thứ tự profile. Ảnh OCR và detector phải đồng ý về ô trống khi phát gợi ý mua hoặc roll.

Dữ liệu chấm gồm Un33d 190 giây và k3soju khoảng 112 giây. Manifest lưu hash, nguồn, PTS, lớp, mô tả ảnh và các frame hiệu chỉnh tách biệt. Scouting thực tế có nhãn từ Un33d. Bài kiểm thử Node bổ sung ca scout giữ nguyên shop, mất dữ liệu, worker lỗi, hết hạn detector và OCR trả muộn sau khi mở lại. [Bộ nhãn và lệnh kiểm media](../validation/set19-auto-context/README.md)

## Chạy lại

~~~bash
capture=/workspace/scratch/set19-context-evidence
cfg=src/data/fixtures/set19-live-game2/auto-context-config.json
out="$capture/replay"
mkdir -p "$out"
cargo build --locked --release --manifest-path rust/shop-change/Cargo.toml

OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
  --video "$capture/un33d-long.mp4" \
  --profile scripts/hud-campaign/un33d-2946880569-game2-combined-1080p.json \
  --config "$cfg" --combined-pilot --auto-context --stride 6 --max-age-ms 450 \
  > "$out/un33d.jsonl"
python3 docs/validation/set19-auto-context/score.py \
  docs/validation/set19-auto-context/un33d.json "$out/un33d.jsonl"

OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
  --video "$capture/k3soju-long.ts" \
  --profile scripts/hud-campaign/k3soju-2947165302-set19-holdout.json \
  --config "$cfg" --combined-pilot --auto-context --stride 6 --max-age-ms 450 \
  > "$out/k3soju.jsonl"
python3 docs/validation/set19-auto-context/score.py \
  docs/validation/set19-auto-context/k3soju.json "$out/k3soju.jsonl"
~~~

Cấu hình thử nghiệm ưu tiên XP, mua Galio rồi roll tìm Draven. Điều kiện chấm gồm gợi ý hợp lệ theo những gì ảnh cho phép và thu hồi kịp thời. Chất lượng ưu tiên chiến thuật cần bộ chấm riêng.

## Số đo ban đầu

Lượt Un33d tại `4c90f6a` nhận đủ 11.400 frame bối cảnh. Replay phát 47 gợi ý gồm 5 XP, 41 roll và 1 mua, với p50/p95 77/168 ms. Sáu gợi ý phát trong các khoảng planning đã khóa nhãn của round 4-1. Có 0 gợi ý mới trong các khoảng đóng có nhãn và 0 gợi ý từ ảnh trước khi mở lại. Không có gợi ý còn hiệu lực tại biên đóng, nên lượt này chưa đo được thời gian thu hồi tại các biên đó. Ảnh frame 1392, PTS `3717233000`, xác nhận ô 5 Galio giá 3 vàng, khớp gợi ý mua. Ở round 4-2 đã chấm, cả bốn mẫu OCR qua guard đều thiếu ô bench trống.

Từ `8b7e94e`, profile tách hai vùng chỉ báo số tướng và thêm ô bench 4 từ frame hiệu chỉnh 6600. Hiệu quả đo trên replay 1× được đối chiếu với lượt trước thay đổi trên cùng media và tập nhãn. [Kế hoạch](../superpowers/plans/2026-12-03-set19-auto-context-replay.md)

Kiểm ảnh ở hai khoảng round 4-2 `[6725, 6739)` và `[6804, 6818)`. Profile chỉ có ô 9 trả chưa biết trên 28/28 frame. Cùng bộ đo trên cùng ảnh, profile có ô 4 trả ô 4 trên 28/28 frame. Ca replay ngắn dùng phiên bản này phát roll 0 vàng từ ba ảnh PTS `3806133000`, `3806233000` và `3807433000`. Cả hai lần gợi ý đang hiện đều được thu hồi khi bằng chứng ô bench mất, trước khi kho đồ thay panel ở frame 6818.

Ở round 4-3, ca ngắn nhận 409/493 frame planning tới lúc chuyển sân. Trong 73 mẫu HUD đã phát, OCR đọc được vàng, cấp, XP, round và giá roll. Cả 73 mẫu thiếu HP vì người chơi chuyển hàng trong bảng bên phải. Replay bỏ qua các hành động cần HP. Phạm vi tối ưu trường HUD của chặng này là bench, nên profile HP vẫn cần theo dõi riêng.

## Kết quả cuối ở 1×

Runtime `8b7e94e`, stride 6 (10 Hz OCR), detector trên từng frame 60 FPS, tuổi mẫu tối đa 450 ms. Bảng đếm từng lần phát, gồm các lần làm mới cùng gợi ý.

| Nguồn | Frame gốc | Gợi ý XP / roll / mua | Planning tự thân mở quyền | p50 / p95 ảnh → gợi ý |
| --- | ---: | ---: | ---: | ---: |
| Un33d 190 giây | 11.400 | 5 / 43 / 0 | 530/834 frame có nhãn | 53 / 86 ms |
| k3soju 112 giây | 6.722 | 11 / 21 / 0 | 200/263 frame có nhãn | 61 / 127 ms |

Un33d phát 7 gợi ý trong planning tự thân đã chấm ở round 4-1, gồm 3 XP và 4 roll. Round 4-2 có 4 roll, gồm 1 trong khoảng khóa ban đầu và 3 trong các khoảng kiểm bổ sung. k3soju phát 1 XP và 14 roll trong planning tự thân đã chấm ở round 4-2. Cả hai nguồn có 0 gợi ý phát trong khoảng đóng có nhãn và 0 gợi ý từ ảnh trước mốc mở lại. Ca mua tự động được kiểm riêng bên dưới.

| Lớp chấm | Un33d khớp pha / khớp góc nhìn / tổng | k3soju khớp pha / khớp góc nhìn / tổng |
| --- | ---: | ---: |
| Planning tự thân | 623 / 720 / 834 | 263 / 202 / 263 |
| Combat tự thân | 0 / 572 / 722 | 0 / 224 / 481 |
| Combat góc nhìn chưa xác định | 0 / 1.321 / 1.321 | 0 / 361 / 361 |
| Chuyển cảnh tự thân | 227 / 211 / 240 | — |
| Chuyển cảnh góc nhìn chưa xác định | 0 / 0 / 2 | 0 / 1 / 1 |
| Che HUD tự thân | 11 / 17 / 80 | 116 / 0 / 117 |
| Che HUD góc nhìn chưa xác định | — | 0 / 121 / 121 |
| Planning ở sân đối thủ | 0 / 15 / 15 | — |

Khớp nhãn góc nhìn chưa xác định gồm các lần cả hai đều trả `unknown`. Bộ đọc chưa định danh được combat trong các khoảng chấm, nhưng tất cả các frame combat đều bị chặn. Hai frame 6425–6426 của Un33d được phép qua guard khi hiệu ứng chọn lõi đang mờ dần. Chúng chưa dẫn đến gợi ý. Số frame được mở trong mọi khoảng đóng khác là 0.

Guard đóng ở frame 2045 lúc portal vừa xuất hiện và frame 6818 lúc kho đồ che shop. Trễ từ PTS đến lúc Node nhận quan sát đóng lần lượt là 1 và 2 ms. Khi camera bắt đầu chuyển sân ở frame 10962, guard đã đóng. Không có gợi ý còn hiệu lực tại các biên đóng có nhãn. Trong toàn lượt Un33d có 6 lần thu hồi gợi ý đang hiện do detector báo mất bối cảnh, mất 1–6 ms tính từ PTS frame mà detector báo đổi. Đây là độ trễ theo log detector, khác với độ trễ ở biên ảnh gốc đã khóa nhãn.

Un33d phát 183 bản ghi HUD. Có 183 đủ vàng/cấp/XP, 153 đủ vàng/cấp/giá roll và cả 5 ô shop, 134 có ô bench trống và 102 có HP. Ba lý do bỏ phổ biến là thiếu chỉ báo số tướng (683), tín hiệu chuyển cảnh (509) và thiếu nút Buy XP (288). k3soju phát 231 HUD, với các số tương ứng là 177, 185, 40 và 231. Các lý do phổ biến là thiếu chỉ báo số tướng (525), không có hành động đạt điều kiện (199) và mẫu quá hạn (144).

## Kiểm chứng từng hành động qua chế độ tự động

Ca mua dùng clip 20 giây `roll-free.mp4` của Un33d, cùng profile và cấu hình tự động. Đổi thứ tự thử nghiệm thành `["buy", "xp", "roll"]` và giữ nguyên chính sách con. Replay phát ba gợi ý Galio ô 3 giá 3 vàng. Crop ảnh gốc frame 576 (PTS `3703633000`) xác nhận giá và danh tính ở ô 3. Ô 5 cũng có một Galio.

Tạo cấu hình ưu tiên mua từ gốc repo. Lệnh này giải các đường dẫn chính sách trước khi ghi cấu hình sang thư mục log.

~~~bash
python3 - "$cfg" "$out/auto-buy-priority.json" <<'PY'
import json
from pathlib import Path
import sys

source, destination = map(Path, sys.argv[1:])
config = json.loads(source.read_text())
for action in config["actionOrder"]:
    if isinstance(config[action], str):
        config[action] = json.loads((source.parent / config[action]).read_text())
config["actionOrder"] = ["buy", "xp", "roll"]
destination.write_text(json.dumps(config))
PY
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
  --video /workspace/scratch/set19-un33d-media/roll-free.mp4 \
  --profile scripts/hud-campaign/un33d-2946880569-game2-combined-1080p.json \
  --config "$out/auto-buy-priority.json" --combined-pilot --auto-context --stride 6 --max-age-ms 450 \
  > "$out/un33d-buy-priority.jsonl"
~~~

## Hồi quy legacy

Đo ở 10 Hz với bốn clip benchmark. Mua Varus, roll 2 vàng, roll 0 vàng và Scarra đều đạt. p95 ảnh đến gợi ý của ba ca hành động lần lượt là 72, 96 và 62 ms. Hai ca XP trận một và trận hai báo có gợi ý đúng trước 11/11 và 7/7 mốc, với 0 gợi ý dùng ảnh cũ tại hoặc sau giao dịch. Số gợi ý còn hiệu lực ngay tại mốc lần lượt là 2/11 và 1/7 vì các guard có thể thu hồi ngay tại cùng mốc hình. [Lệnh và fixture legacy](set19-replay-benchmark.md) · [Lệnh và fixture XP](set19-replay-integration.md)

Bộ kiểm thử đạt 236 Node, 10 Rust và 46 Python. Năm test Python Set 18 bỏ qua do thiếu `TFT_SET18_ART_ZIP`. Bản ghi gốc ở ngoài Git trong `/workspace/scratch/set19-context-evidence/`.

~~~bash
npm test
cargo test --locked --manifest-path rust/shop-change/Cargo.toml
python3 -m unittest discover -s scripts -p 'test*.py'
~~~
