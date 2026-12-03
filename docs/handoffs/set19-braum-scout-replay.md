# Replay scout Braum trên VOD k3soju

Nhánh tích hợp ghép runtime replay `9494fc4` và bộ nhãn `ea574d9`. Profile Braum dùng HUD profile k3soju đã có, ba vùng đối chiếu người chơi và sân, và hai crop ô ở hàng trước round 4-7. Phép xoay `rot180` đổi tọa độ ảnh sang tọa độ của chủ bàn. Chỉ hai ô được cấu hình, nên roster tối đa là `partial`. [Nhãn và nguồn video](../validation/set19-scout-holdout/real-move-validation.md)

Mẫu hiệu chỉnh lấy từ frame 285, 293 và 294. Hai mốc đổi ô 288–289 không được dùng làm mẫu. Lượt đầu đọc đúng hai mốc đổi ô và bỏ sót Braum ở frame 296. Sau khi thấy lỗi ở lượt chấm đầu, một mẫu Braum từ frame 294 được thêm để kiểm độ nhạy với hiệu ứng dưới chân. Các mốc chấm giữ nguyên. Kết quả đo độ phù hợp với clip này, cùng góc camera và cùng sân.

| Frame | PTS với time base 1/90000 | Braum | Ô trống |
| --- | ---: | --- | --- |
| 288 | 912835440 | (3,3) | (3,4) |
| 289 | 912836970 | (3,4) | (3,3) |

Chủ bàn ở cả hai mốc là `grass-green-lamps-r47`. Hai ô đều có bằng chứng pixel trực tiếp. Bài chấm [holdout](../validation/set19-scout-holdout/score.mjs) chạy trên trace runtime, còn đoạn lệnh dưới đây kiểm thêm hai ô trống tại PTS đổi vị trí. Profile này phục vụ replay fixture cụ thể. Một phép thử gợi ý trên VOD thật cần profile đủ 28 ô và bằng chứng về lại sân mình trong planning.

## Lượt kiểm định

Clip 1080p60 có 600 frame. Replay 1× xuất đủ 600 bản ghi bàn. Trình chấm đối chiếu đúng 5/5 mốc có nhãn bắt buộc. Hai mốc 288 và 289 xuất dữ kiện trễ lần lượt 4 ms và 1 ms so với đồng hồ phát. Cả clip chạy 13,68 giây tính từ lúc khởi động. Có 0 `scoutMove` và 0 gợi ý xếp cờ. Độ trễ này được đo sau khi replay đã chuẩn bị trước dữ kiện.

## Tái tạo

Chạy từ gốc repo với Python, FFmpeg, Tesseract, Node và Rust. Giữ clip và log ngoài Git.

```bash
set -e
run=$(mktemp -d)
d=docs/validation/set19-scout-holdout
manifest="$d/k3soju-braum-move.json"
python3 "$d/verify.py" --manifest "$manifest" recover "$run/braum.ts"
python3 "$d/verify.py" --manifest "$manifest" verify "$run/braum.ts" "$run/frames"
cargo build --locked --release --manifest-path rust/shop-change/Cargo.toml

python3 - "$run/combined.json" <<'PY'
import json
from pathlib import Path
import sys

base = Path("src/data/fixtures/set19-live-game2/auto-context-config.json").resolve()
config = json.loads(base.read_text())
for key in ("buy", "roll", "xp"):
    if isinstance(config.get(key), str):
        config[key] = str((base.parent / config[key]).resolve())
config["positioning"] = {"unitId": "galio", "opponentUnitId": "varus"}
Path(sys.argv[1]).write_text(json.dumps(config))
PY

time OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js --video "$run/braum.ts" \
  --profile scripts/hud-campaign/k3soju-2947165302-set19-holdout.json \
  --scout-profile scripts/hud-campaign/k3soju-2947165302-braum-scout.json \
  --config "$run/combined.json" --auto-context --combined-pilot \
  --stride 6 --max-age-ms 450 > "$run/runtime.jsonl"
node "$d/score.mjs" "$manifest" "$run/runtime.jsonl"

python3 - "$run/runtime.jsonl" <<'PY'
import json
import sys

with open(sys.argv[1]) as stream:
    rows = [json.loads(line) for line in stream]
boards = {row["frame"]: row for row in rows if row["type"] == "boardObservation"}
assert len(boards) == 600
for frame, pts, occupied, vacant in [(288, 912835440, 3, 4), (289, 912836970, 4, 3)]:
    row = boards[frame]
    assert row["pts"] == pts and row["timeBase"] == [1, 90000]
    board = row["boardObservation"]
    assert board["owner"] == "grass-green-lamps-r47"
    roster = board["opponent_board"]["value"]
    assert roster["enumeration"] == "partial"
    assert len(roster["units"]) == len(board["empty_cells"]) == 1
    unit = roster["units"][0]
    assert unit["identity"]["value"]["id"] == "braum"
    position = unit["position"]["value"]
    empty = board["empty_cells"][0]["value"]
    assert (position["row"], position["col"]) == (3, occupied)
    assert (empty["row"], empty["col"]) == (3, vacant)
    print(frame, pts, row["emittedAtMediaMs"] - row["mediaTimeMs"], "ms")
assert not any(row["type"] == "scoutMove" or
               (row["type"] == "suggestion" and row["action"] == "position") for row in rows)
PY
```
