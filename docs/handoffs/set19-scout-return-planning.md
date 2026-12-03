# Realtime replay qua mốc scout về bàn mình

Profile `k3soju-2947165302-round45-planning.json` dùng cho VOD k3soju 2947165302, round 4-5, góc sân xanh tím. Profile giữ nguyên các vùng OCR và cấu hình scout trước đó. Vùng kiểm planning dùng hai phần của dấu sức chứa trên sân, tránh phần portal động ở giữa. Hai chi tiết sân xác nhận bàn mình. Hình nút roll xác nhận shop đang có điều khiển. Các mẫu lấy từ frame 820. Vùng lưới xếp quân ở frame 900 chặn gợi ý trong lúc kéo quân, kể cả khi shop đã hiện sau hiệu ứng. Vùng chữ Combat lấy từ frame 1260 và là bằng chứng âm bổ sung. Sau khi banner biến mất, thiếu dấu sức chứa vẫn giữ guard đóng trên đoạn combat đã kiểm.

Cửa sổ gốc nối segment 302 và 303. Lượt kiểm dài hơn nối thêm 304 để bao gồm giao tranh trên cùng sân, với SHA-256 `44d41a124af0220180df7f84c38c2c9d4d9d3203fe4df8e38543335e2eb5618a` và 1.800 frame gốc. Các mốc 810 và 840 lấy từ nhãn độc lập đã đóng băng. Frame 937 và 1018 cho thấy lưới kéo quân khi shop đã hiện, còn frame 1380 và 1730 cho thấy combat sau khi banner biến mất. Đây là kiểm định theo clip đã biết, cùng nguồn và profile. [Nhãn gốc hai chủ bàn](../validation/set19-scout-holdout/k3soju-two-owners-45.json)

## Kết quả 1×

Guard mở lại ở frame 805 và mở ở cả hai mốc nhãn 810 và 840. Guard đóng ở sáu mốc scout, bốn mốc kéo quân đã chấm và toàn bộ 600 frame của segment combat. Replay ghi đủ 1.800 bản ghi ngữ cảnh, 1.800 bản ghi bàn và 300 mẫu OCR. Hai ca quay lại cùng sân và đổi chủ sân đạt trình chấm. Có 0 `scoutMove` và 0 gợi ý xếp cờ. Lượt thử này xác nhận việc mở guard với dữ kiện scout còn một phần. Nghiệm thu ca dương đầu cuối vẫn cần hai quan sát đủ bàn và điều kiện xếp cờ phù hợp.

## Chạy lại

Chuẩn bị `run`, cấu hình Galio/Varus `combined.json` và build Rust theo [bàn giao Braum](set19-braum-scout-replay.md). Chạy từ gốc repo, dùng FFmpeg 7.1.5 nếu cần khớp hash PNG.

```bash
set -e
d=docs/validation/set19-scout-holdout
python3 - "$d/k3soju-two-owners-45.json" "$run/planning-combat.json" <<'PY'
import json
from pathlib import Path
import sys

manifest = json.loads(Path(sys.argv[1]).read_text())
source = manifest["source"]
source["segments"].append("304.ts")
source["vod_interval_s"][1] = "3076.000"
source["media_sha256"] = "44d41a124af0220180df7f84c38c2c9d4d9d3203fe4df8e38543335e2eb5618a"
source["frame_count"] = 1800
Path(sys.argv[2]).write_text(json.dumps(manifest))
PY
python3 "$d/verify.py" --manifest "$run/planning-combat.json" recover "$run/planning-combat.ts"
python3 "$d/verify.py" --manifest "$run/planning-combat.json" verify "$run/planning-combat.ts" "$run/frames"
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js --video "$run/planning-combat.ts" \
  --profile scripts/hud-campaign/k3soju-2947165302-round45-planning.json \
  --scout-profile scripts/hud-campaign/k3soju-2947165302-two-owners-scout.json \
  --config "$run/combined.json" --auto-context --combined-pilot \
  --stride 6 --max-age-ms 450 > "$run/planning-runtime.jsonl"
node "$d/score.mjs" "$run/planning-combat.json" "$run/planning-runtime.jsonl"

python3 - "$run/planning-runtime.jsonl" <<'PY'
import json
import sys

with open(sys.argv[1]) as stream:
    rows = [json.loads(line) for line in stream]
ctx = {row["frame"]: row for row in rows if row["type"] == "contextObservation"}
assert set(ctx) == set(range(1800))
for frame, pts in [(810, 280937970), (840, 280982970)]:
    row = ctx[frame]
    assert row["pts"] == pts and row["timeBase"] == [1, 90000]
    assert (row["phase"], row["view"], row["eligible"]) == ("planning", "self", True)
for frame in (210, 240, 570, 600, 660, 690):
    assert ctx[frame]["view"] == "scouting" and not ctx[frame]["eligible"]
for frame in (900, 937, 980, 1018):
    assert ctx[frame]["phase"] == "occluded" and not ctx[frame]["eligible"]
assert ctx[1260]["phase"] == "combat"
assert not any(ctx[f]["eligible"] for f in range(1200, 1800))
assert not any(row["type"] == "scoutMove" or
               (row["type"] == "suggestion" and row["action"] == "position") for row in rows)
PY
```
