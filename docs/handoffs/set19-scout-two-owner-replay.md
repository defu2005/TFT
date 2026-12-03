# Kiểm hai chủ bàn qua replay k3soju Set 19

Nhánh tích hợp ghép profile Braum và sửa replay dưới tải tại `58c75f5` với bộ holdout `e25fa13`. Ba clip mới được xác minh hash, PTS và 20 ảnh. Bốn ca chạy qua cache bằng nhãn tay đều đạt; chưa có ca dương đủ 28 ô. [Ứng viên và nhật ký rà nguồn](../validation/set19-scout-holdout/full-board-holdout.md)

Profile `k3soju-2947165302-two-owners-scout.json` dùng frame 225 và 585 để hiệu chỉnh sân nhạc xanh, frame 675 cho sân rồng cam. Các mốc nghiệm thu 210, 240, 570, 600, 660 và 690 dùng nhãn đã khóa. Profile nhận diện chủ sân bằng vùng sân và vùng leaderboard. Trên sân xanh nó đọc một ô Braum. Trên sân cam chỉ xác nhận chủ sân, vì chưa có nhãn danh tính quân đủ để hiệu chỉnh. Scout vẫn giữ dữ liệu một phần.

Hai ca replay chấm việc quay lại sân xanh và sau đó chuyển sang sân cam. Mốc về nhà có bằng chứng hình ảnh trong manifest. Profile HUD hiện tại chưa xác nhận được planning ở các mốc về nhà. Vì vậy ca này kiểm nhận diện hai chủ sân, vị trí ổn định của Braum và việc không tạo đổi ô từ dữ kiện một phần. Nó chưa kiểm một lượt mở guard ở sân mình trên VOD thật.

Cả hai ca đạt trên trace runtime ở tốc độ 1×, với đủ 1.200 frame và 200 mẫu OCR. Bốn mốc sân xanh đều nhận Braum ở ô `(1,3)`, hai mốc sân cam đều nhận đúng chủ sân. Toàn clip có 0 `scoutMove` và 0 gợi ý xếp cờ. Node đạt 267 test, gồm 14 test bộ chấm và kiểm ô.

## Tái tạo

Tạo `combined.json` có cấu hình Galio/Varus và build Rust theo [bàn giao Braum](set19-braum-scout-replay.md). Dùng lại đường dẫn tuyệt đối `run` cho lượt chạy.

```bash
set -e
d=docs/validation/set19-scout-holdout
manifest="$d/k3soju-two-owners-45.json"
python3 "$d/verify.py" --manifest "$manifest" recover "$run/two-owners.ts"
python3 "$d/verify.py" --manifest "$manifest" verify "$run/two-owners.ts" "$run/frames"
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js --video "$run/two-owners.ts" \
  --profile scripts/hud-campaign/k3soju-2947165302-set19-holdout.json \
  --scout-profile scripts/hud-campaign/k3soju-2947165302-two-owners-scout.json \
  --config "$run/combined.json" --auto-context --combined-pilot \
  --stride 6 --max-age-ms 450 > "$run/two-owners-runtime.jsonl"
node "$d/score.mjs" "$manifest" "$run/two-owners-runtime.jsonl"

python3 - "$run/two-owners-runtime.jsonl" <<'PY'
import json
import sys

with open(sys.argv[1]) as trace:
    rows = [json.loads(line) for line in trace]
boards = {row["frame"]: row["boardObservation"] for row in rows
          if row["type"] == "boardObservation"}
assert len(boards) == 1200
for frame in (210, 240, 570, 600):
    board = boards[frame]
    assert board["owner"] == "blue-music-36"
    roster = board["opponent_board"]["value"]
    assert roster["enumeration"] == "partial"
    unit, = roster["units"]
    tile = unit["position"]["value"]
    assert (unit["identity"]["value"]["id"], tile["row"], tile["col"]) == ("braum", 1, 3)
for frame in (660, 690):
    board = boards[frame]
    assert board["owner"] == "orange-dragon-22"
    assert board["opponent_board"]["value"] is None
assert not any(row["type"] == "scoutMove" or
               (row["type"] == "suggestion" and row["action"] == "position") for row in rows)
PY
```
