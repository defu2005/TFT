# Nhãn replay bối cảnh Set 19

Tập chấm gồm hai đoạn 1080p60 lấy từ Twitch HLS. Un33d kéo dài 190 giây từ round 3-7 đến 4-3. k3soju kéo dài khoảng 112 giây, có hai pha giao tranh, màn chọn lõi và Team Planner. Patch 19.1 được suy luận từ lịch phát hành và tộc hệ trong VOD. [Un33d](https://www.twitch.tv/videos/2946880569?t=1h00m30s) · [k3soju](https://www.twitch.tv/videos/2947165302?t=11m41s)

Mỗi khoảng có biên nửa mở theo frame nguồn và PTS gốc. Ảnh cách khoảng 2 giây dùng để tìm lớp và tìm biên, sau đó xem lại các mốc quan trọng ở FPS nguồn. Các khoảng dài ghi nhãn theo cảnh và mốc đã đối chiếu, với khả năng bỏ sót che khuất ngắn giữa các mốc lấy mẫu. Các vùng chưa chấm giữ ngoài danh sách. `unknown` giữ riêng cho góc nhìn chưa xác định. Frame trong `calibration_frames` nằm ngoài tập chấm. Các JSON này chỉ dùng ngoài đường replay. [Un33d](un33d.json) · [k3soju](k3soju.json)

Ở Un33d, frame 502 còn scene trống cuối round 3-7. Frame 503 hiện shop và chỉ báo số tướng của round 4-1. Crop gốc cho thấy frame 2045 có vệt xanh đầu tiên của portal đi qua chỉ báo. Frame 10961 là sân mình kèm shop. Frame 10962 hiện nút quay về và nền sân đen trong lúc đổi cảnh. Frame 10964 hiện sân đối thủ. Thời điểm thu hồi scouting tính từ frame 10962. k3soju bổ sung ca Team Planner và lúc camera giao tranh đi sang arena cùng kiểu nhưng tinh thể cyan đổi bên. Tập scouting có nhãn hiện đến từ Un33d.

Bốn khoảng có thuộc tính `review: supplemental` kiểm tra round 4-2 sau lượt dò ngắn. Người chấm đã biết vị trí gợi ý, rồi kiểm lại ảnh theo từng frame quanh lúc kết thúc kéo quân và mở kho đồ. Các ảnh này dùng để xác minh hành động và thời điểm thu hồi. Chúng nằm ngoài ảnh tạo chữ ký profile.

## Khôi phục và kiểm tra

Từ gốc repo, với `yt-dlp`, `curl`, FFmpeg và Python 3.11+.

~~~bash
python3 - /workspace/scratch/set19-context-evidence <<'PY'
import json
from pathlib import Path
import runpy
import sys

directory = Path(sys.argv[1])
helpers = runpy.run_path("docs/validation/set19-vod-holdout.py")
for manifest in sorted(Path("docs/validation/set19-auto-context").glob("*.json")):
    labels = json.loads(manifest.read_text())
    media = helpers["recover"](labels, labels, directory)
    pts, fps = helpers["verify_media"](labels, media)
    assert fps == labels["source_fps"]
    excluded = {entry["frame"] for entry in labels["calibration_frames"]}
    assert all(pts[entry["frame"]] == entry["pts"] for entry in labels["calibration_frames"])
    previous_end = 0
    for row in labels["intervals"]:
        start, end = row["start_frame"], row["end_frame"]
        assert previous_end <= start < end < len(pts)
        assert (pts[start], pts[end]) == (row["start_pts"], row["end_pts"])
        assert excluded.isdisjoint(range(start, end))
        previous_end = end
    print(f"{manifest}: {len(labels['intervals'])} intervals and {len(pts)} source PTS verified")
PY

ffmpeg -v info -copyts -i /workspace/scratch/set19-context-evidence/un33d-long.mp4 \
  -map 0:v:0 -vf 'select=between(n\,10960\,10965),showinfo' \
  -fps_mode passthrough -frames:v 6 /workspace/scratch/set19-context-evidence/scout-%02d.png
~~~

## Baseline thủ công

Bản `27c7a1c` dùng cửa sổ thủ công 4-1 trong clip Un33d 70 giây. Chạy với profile `un33d-2946880569-game2-combined-1080p.json`, `combined-config.json`, `--combined-pilot --stride 6 --max-age-ms 450` và `OMP_THREAD_LIMIT=1`. Bin Rust build bằng `cargo build --locked --release --manifest-path rust/shop-change/Cargo.toml`. [Lệnh chạy và baseline trước đó](../../handoffs/set19-combined-pilot.md)

Lượt này có 12 gợi ý trong cửa sổ thủ công gồm 9 XP và 3 roll. p50/p95 ảnh đến gợi ý là 116/153 ms, đo cùng lúc với các lượt giải mã phục vụ gắn nhãn. Trong 530 bản ghi HUD đã qua guard, 505 có vàng/cấp/XP, 503 có vàng/cấp/giá roll và mảng shop, 167 có ô bench trống và 453 có HP. Số có mảng shop bao gồm các mảng còn ô chưa đọc. 152 mẫu bị guard loại trước khi phát HUD. Hai mốc biên đã đối chiếu ở 4-1 và 4-3 được giữ riêng để đo bản tự động.
