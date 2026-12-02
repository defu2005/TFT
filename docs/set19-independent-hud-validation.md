# Kiểm định HUD Set 19.1 độc lập

## Nguồn và căn cứ patch

Nguồn là VOD công khai của Scarra, không phải Un33d: [Twitch VOD 2946515910](https://www.twitch.tv/videos/2946515910), tiêu đề “2:30 a game with friends thats quite sloppy in nature”. Metadata Twitch ghi VOD bắt đầu lúc 2026-12-01 21:50:35 UTC, dài 23.601 giây. Đoạn kiểm định là 30:00–30:30 của VOD, tương ứng 2026-12-01 22:20:35–22:21:05 UTC.

[Riot công bố TFT patch 19.1](https://teamfighttactics.leagueoflegends.com/en-us/news/game-updates/teamfight-tactics-patch-19-1/) lúc 2026-12-01 19:00 UTC. VOD được phát sau thời điểm đó; ảnh gốc trong đoạn cho thấy trận TFT đang chơi. Fixture ghi set 19 và patch 19.1 ở trạng thái `inferred` dựa trên thời gian phát hành và thời điểm VOD. VOD này không hiện chuỗi client build; vì vậy bản build thực tế chưa được xác minh trực tiếp.

## Đoạn và PTS

Đoạn 30 giây ở stage 4-2, góc nhìn người chơi trong planning. Media kiểm định là ba segment Twitch HLS gốc ghép nối ngoài Git tại `/workspace/scratch/tft-set19-independent/scarra-30m-native.ts`: 1920×1080, 60 fps, 1.800 frame, time base 1/90.000. Hash SHA-256: `32366a34a50a4cd6563968510ac31f59dfcc06f96f137d3e80534fabff7a420c`.

PTS đầu là 167.582.880 (1862,032 giây trên đồng hồ HLS). HLS neo frame đầu vào mốc VOD 30:00; offset giữa đồng hồ HLS và đồng hồ VOD là 62,032 giây. Fixture giữ PTS của segment gốc, không đặt lại về 0. Vì vậy PTS `167585940` là **1862,066 giây trên đồng hồ HLS**, tương ứng khoảng **30:00,034 trên VOD**.

13 ảnh PNG không nằm trong Git. `input.json` giữ đường dẫn tương đối `evidence/frame-NNNN.png` tính từ chính thư mục fixture và SHA-256 của từng ảnh; profile và nhãn không cần sửa khi ảnh được khôi phục. Để lấy lại cùng media từ Twitch (cần `yt-dlp`, `curl`, `ffmpeg`, Python 3; nếu Twitch yêu cầu quyền xem thì cần phiên đăng nhập hợp lệ):

```sh
cd /workspace/TFT
mkdir -p /tmp/scarra-hls /tmp/scarra-frames
yt-dlp --compat-options no-certifi --skip-download --dump-single-json \
  'https://www.twitch.tv/videos/2946515910' > /tmp/scarra-hls/info.json
python3 - <<'PY'
import json
from urllib.parse import urljoin
info = json.load(open('/tmp/scarra-hls/info.json'))
fmt = next(f for f in info['formats'] if f.get('height') == 1080 and f.get('protocol') == 'm3u8_native')
open('/tmp/scarra-hls/playlist-url', 'w').write(fmt['url'])
PY
curl -fsSL "$(cat /tmp/scarra-hls/playlist-url)" -o /tmp/scarra-hls/playlist.m3u8
python3 - <<'PY'
from pathlib import Path
from urllib.parse import urljoin
import subprocess
base = Path('/tmp/scarra-hls')
url = (base / 'playlist-url').read_text()
elapsed, length, selected = 0.0, None, []
for line in (base / 'playlist.m3u8').read_text().splitlines():
    if line.startswith('#EXTINF:'):
        length = float(line.split(':', 1)[1].split(',', 1)[0])
    elif line and not line.startswith('#'):
        end = elapsed + length
        if end > 1800 and elapsed < 1830:
            selected.append(urljoin(url, line))
        elapsed = end
if len(selected) != 3:
    raise SystemExit(f'Expected the same three HLS segments, got {len(selected)}; inspect the manifest/window.')
for i, segment in enumerate(selected, 1):
    subprocess.run(['curl', '-fsSL', '--retry', '3', segment, '-o', str(base / f'seg{i:03}.ts')], check=True)
PY
cat /tmp/scarra-hls/seg001.ts /tmp/scarra-hls/seg002.ts /tmp/scarra-hls/seg003.ts \
  > /tmp/scarra-hls/scarra-30m-native.ts
sha256sum /tmp/scarra-hls/scarra-30m-native.ts
```

Hash media kỳ vọng: `32366a34a50a4cd6563968510ac31f59dfcc06f96f137d3e80534fabff7a420c`. Nếu manifest Twitch đã thay đổi và không còn đúng ba segment khớp khoảng 1800–1830 giây, cần chọn lại các URI HLS phủ đúng khoảng này rồi so hash; không coi media khác hash là bản đã xác minh. Giải mã đúng frame theo số frame 0-based trong fixture (ví dụ frame 2):

```sh
ffmpeg -copyts -i /tmp/scarra-hls/scarra-30m-native.ts \
  -vf "select='eq(n,2)'" -fps_mode passthrough -frames:v 1 \
  /tmp/scarra-frames/frame-0002.png
sha256sum /tmp/scarra-frames/frame-0002.png
```

Lặp lại với mỗi `at.frame`, đặt tên theo `evidence/frame-NNNN.png`, rồi kiểm tra SHA-256 với `evidence[].sha256` trong `input.json`. Các ảnh đã dùng để gán nhãn không được kèm vào nhánh này.

Lượt roll đầu tiên được xác định khi toàn bộ năm ô đổi giữa frame 1 và frame 2. Vàng đổi từ 68 xuống 66; PTS frame đổi đầu tiên là **167585940**, tức **1862,066 giây trên đồng hồ HLS** và khoảng **30:00,034 trên VOD**. Nút roll bị webcam che nên giá nút giữ trạng thái `obscured`; mức 2 vàng trong event là suy luận từ số dư và lần làm mới toàn shop. Có thêm hai lần refresh được ghi ở frame 29 (PTS 167626440, vàng 66→64) và frame 178 (PTS 167849910, vàng 56→54).

Một đoạn shop đứng yên để kiểm tra báo đổi nhầm của Rust nằm chính xác ở frame 1.200–1.799 (VOD **30:20–30:29,984**): shop `Kennen, Nasus, Draven, ô trống, Lux` không đổi, vàng giữ 6. Có trỏ chuột, tooltip của tướng và thông báo lên cấp của người chơi khác ngoài vùng shop. Ở frame 153, con trỏ nằm trên ô shop trống trong khi shop giữ nguyên đến frame 177.

## Nhãn thủ công

Nhãn được ghi từ ảnh giải mã gốc trước khi xem kết quả OCR. Tệp `src/data/fixtures/set19-independent-scarra/input.json` theo `tft.vod.input.v1` ghi PTS cho từng snapshot và từng slot shop. Bậc tướng (cost tier) và giá mua là hai trường riêng, cùng tham chiếu danh mục Set 19. Slot trống được ghi rõ. HP, cấp và XP đọc được lần lượt là 19, 6 và 8/36 ở các frame không bị che; giá nút roll bị webcam che trên toàn đoạn. Tại frame 1.200 tooltip che phần đọc HP nên trường này được đánh dấu `obscured`.

Các snapshot kiểm tra gồm frame 0, 1, 2, 28, 29, 118, 153, 177, 178, 900, 1.200, 1.500 và 1.799. Ví dụ hai trạng thái đầu: frame 0 có 68 vàng, shop `trống / Sett 1 / Illaoi 2 / Taric 1 / Braum 3`; frame 2 có 66 vàng và shop `Renekton 2 / Lucian 2 / Amumu 3 / Neeko 1 / Lux 2`. Các số sau tên là giá mua; cost tier được lưu riêng trong fixture.

## ROI, lệnh và kết quả OCR

Profile riêng cho VOD nằm ở `scripts/hud-campaign/scarra-2946515910-1080p.json`. ROI được căn trên phần đầu clip (frame 0–2); các mốc từ 15 giây trở đi dùng làm holdout. Bộ đọc thử nghiệm chạy ở tốc độ gốc, lấy mỗi frame thứ 15 ở 4 Hz và mỗi frame thứ 6 ở 10 Hz:

```sh
cd /workspace/TFT
OMP_THREAD_LIMIT=1 python3 scripts/read-set19-vod-hud.py \
  --video /workspace/scratch/tft-set19-independent/scarra-30m-native.ts \
  --profile scripts/hud-campaign/scarra-2946515910-1080p.json --stride 15 \
  > /tmp/scarra-4hz.jsonl
OMP_THREAD_LIMIT=1 python3 scripts/read-set19-vod-hud.py \
  --video /workspace/scratch/tft-set19-independent/scarra-30m-native.ts \
  --profile scripts/hud-campaign/scarra-2946515910-1080p.json --stride 6 \
  > /tmp/scarra-10hz.jsonl
```

| Trường | 4 Hz | 10 Hz | Đối chiếu holdout 15/20/25 giây |
|---|---:|---:|---|
| Mẫu OCR | 120, 0 frame rơi | 300, 0 frame rơi | — |
| Vàng có kết quả | 115/120 | 284/300 | 3/3 đúng ở 11, 6, 6 vàng |
| HP | 0/120 | 0/300 | 0/2; một mốc bị che, hai mốc đọc được thủ công |
| Cấp | 0/120 | 0/300 | 0/3; số `6` thấy được trong HUD nhưng ROI/reader không xác nhận cấp |
| XP | 0/120 | 0/300 | 0/3; ảnh gốc ghi 8/36 |
| Stage/round | 2/120 | 3/300 | không có kết quả đúng tại ba mốc holdout (nhãn 4-2) |
| Giá nút roll | 0/120 | 0/300 | không chấm; webcam che nhãn giá |
| Nhận diện tướng trong shop | 300 slot có tên / 600 slot tổng | 737 / 1.500 slot tổng | 7/13 ô tướng đúng; không tính ô trống là tên |
| Giá mua shop có kết quả | 130/600 | 320/1.500 | 3/13 ô tướng đúng giá |
| Đủ cả năm ô shop | 0/120 | 0/300 | Không có snapshot nào đủ năm ô; ô trống không được phân biệt với OCR thất bại |

Ở cả hai nhịp, 7/13 ô tướng có tên ở ba mốc holdout được nhận diện đúng cùng bậc catalog; giá mua đúng 3/13. Kết quả shop tổng thể cho thấy profile vẫn đọc thiếu một số tên/giá và không nhận diện ô trống; các tỷ lệ đó là số field có output, không phải độ chính xác. Ở holdout, các output shop đã có tên đều khớp một phần nhưng không có snapshot nào đủ cả năm ô. Bộ đọc có hỗ trợ HP, XP, stage/round và giá roll, song ROI/ảnh webcam của VOD này không cho kết quả dùng được. Dữ liệu thủ công trong fixture là nhãn tham chiếu, không phải đầu ra OCR. File stdout 10 Hz có 300 dòng JSON hợp lệ và thêm một dòng `}` khi tiến trình đóng; số mẫu ở bảng chỉ đếm các JSON hợp lệ. Trường `set`/`patch` trong output là metadata catalog của reader, không phải phép xác nhận từ ảnh.

## Lệnh xác minh fixture

```sh
cd /workspace/TFT
python3 - <<'PY'
import json
from pathlib import Path
from jsonschema import Draft202012Validator
schema = json.loads(Path("schemas/tft.vod.input.v1.schema.json").read_text())
record = json.loads(Path("src/data/fixtures/set19-independent-scarra/input.json").read_text())
Draft202012Validator.check_schema(schema)
Draft202012Validator(schema).validate(record)
PY
```

Media tải xuống và kết quả OCR ở ngoài Git.

## Kiểm định bộ dò shop Rust trên clip gốc

Đã tải lại ba segment HLS gốc và đối chiếu SHA-256 của clip với fixture. FFprobe xác nhận 1.800 frame, time base 1/90.000 và PTS của 13 snapshot. Bộ dò chạy độc lập ở tốc độ 1× với bản Rust `735c978` và profile Scarra. Chạy các lệnh sau từ checkout của bản Rust, với `SCARRA_CLIP` trỏ đến clip ghép từ HLS và `SCARRA_PROFILE` trỏ đến profile Scarra trên nhánh replay.

```sh
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
python3 scripts/detect-set19-shop.py --video "$SCARRA_CLIP" --profile "$SCARRA_PROFILE"
```

| Mốc shop đổi trong fixture | Frame bộ dò xác nhận | Trễ theo PTS |
|---:|---:|---:|
| 2 | 3 | 16 ms |
| 29 | 30 | 16 ms |
| 178 | 179 | 16 ms |

Trong khoảng shop giữ nguyên nội dung từ frame 1.200 đến 1.799, bộ dò phát hai tín hiệu `shopChange`. Đối chiếu ảnh liền kề cho thấy bảng `Sell for 2g` che shop ở frame 1.744 và shop hiện lại ở frame 1.762. Trước và sau bảng che, năm ô vẫn là Kennen, Nasus, Draven, ô trống và Lux, với 6 vàng.

| Trạng thái ảnh | Frame đầu tiên | Frame báo nhầm | PTS báo nhầm |
|---|---:|---:|---:|
| Bảng bán quân che shop | 1.744 | 1.745 | 170200440 |
| Shop hiện lại với cùng nội dung | 1.762 | 1.763 | 170227350 |

Tiêu chí hồi quy trên đoạn này là ghi nhận shop bị che rồi hiện lại, giữ nguyên phiên bản shop và phát **0** sự kiện đổi nội dung. Ba lượt đổi đã gắn nhãn vẫn cần được phát hiện. Phép đo chạy trực tiếp trên ảnh, nên không phụ thuộc OCR hay giá nút roll. Ba mốc có nhãn và đoạn shop giữ nguyên là phạm vi đã chấm.
