# Pilot scout và gợi ý xếp cờ Set 19

Nhánh `codex/set19-scout-positioning` bắt đầu từ `4c678698ba9edd0b4131e69a0f0f09decb2183c8` trên `codex/set19-scout-plan`. Pilot chạy opt-in trong replay offline. Ca thật xác nhận hai lượt scout lại cùng chủ bàn và cùng ô của Gragas. Đường chạy từ đổi ô đến gợi ý đã được kiểm bằng fixture hình ảnh phát 1×. Chưa tìm được cặp ảnh VOD thật xác nhận cùng đối thủ đổi ô đủ để chấm gợi ý đầu cuối. [Kế hoạch](../superpowers/plans/2026-12-03-set19-scout-positioning.md)

## Bằng chứng từ ảnh gốc

Nhãn thật được khóa tại `07558a7` trước khi đánh giá bộ đọc. Chỉ dùng frame 294 và 1128 để căn profile. Sáu frame chấm giữ riêng, mỗi ảnh PNG có SHA-256. Đối thủ được định danh bằng dấu đang xem trên bảng người chơi và chữ ký ảnh đại diện, kết hợp dấu hiệu sân. PTS dưới đây là số tick gốc. Bản 19.1 được suy luận theo ngày VOD và các tướng, traits thấy trên ảnh. Chưa xác minh chuỗi build trực tiếp trong client. [Nhãn đã khóa](../validation/set19-scout/un33d-repeat.json) · [Profile](../../scripts/hud-campaign/un33d-2946880569-scout-pilot.json) · [Riot 19.1](https://teamfighttactics.leagueoflegends.com/en-us/news/game-updates/teamfight-tactics-patch-19-1/)

| Khoảng VOD (giây) | Tệp | SHA-256 | Phần đã rà |
| --- | --- | --- | --- |
| Un33d 3630–3820 | `un33d-long.mp4` | `99f2faa8ea101de64ada8ef8760b3d8d9c34a71578450f98e09497a2706d` | 1080p60, 11.400 frame. Frame 10962 dẫn tới đoạn chuyển sân. |
| Un33d 3810–3840 | `scout.mp4` | `575465a7c5c1e2ac0557630b02dec1aceb023db14a4d3ff6a010b813c8ae82b7` | Clip chấm. 1080p60, time base 1/1000000, PTS đầu `3874033000`, 1.800 frame. |
| Un33d 3810–3940 | `un33d-extension.mp4` | `44d7a7d93dabced8c17d6d6c4a9ca330d64ddd1223f4c406e5f8a612edcba8ab` | Rà ảnh ở 0,5 FPS để tìm lượt scout, sau đó kiểm ảnh gốc quanh ứng viên. |
| k3soju 953,633–1104,650 | `k3soju-alternate.ts` | `075d23d840342f3f92c0e0e718fdf5e2ad744766312b674d96e1c7ad3352da10` | Time base 1/90000. Frame 2340 (`94919940`) và 2820 (`95639940`) cùng chủ bàn, quân thấy rõ đứng cùng vị trí. Frame 2400 (`95009940`) có sân xanh tương tự và dấu chọn ở đối thủ khác. |

Các khoảng trên theo playlist HLS. Clip chấm đã tải lại và kiểm 1.800 PTS cùng sáu hash ảnh. Hai lượt Un33d dưới đây chỉ có nhãn chắc chắn cho một quân. Phần còn lại của sân chưa được kiểm kê để kết luận cả bàn đứng yên. [Un33d](https://www.twitch.tv/videos/2946880569?t=1h3m30s) · [k3soju](https://www.twitch.tv/videos/2947165302?t=17m34s)

| Frame | PTS | Quan sát khóa nhãn |
| ---: | ---: | --- |
| 162 | `3876733000` | Tương ứng frame 10962 của clip 190 giây. Camera đang chuyển sân, chưa thể xác định chủ bàn. |
| 300 | `3879033000` | Lượt scout thứ nhất, `opponent-blue` ở hàng thứ tư. Gragas ở (3,0) theo chiều chủ bàn. |
| 306 | `3879133000` | Sân đỏ ngoài profile, giữ roster chưa biết. |
| 510 | `3882533000` | Đã về sân mình, bảng bán quân và thao tác kéo che dữ kiện. |
| 900 | `3889033000` | Scout lại `opponent-blue`. Gragas vẫn ở (3,0). |
| 1140 | `3893033000` | Sân mình trong hiệu ứng portal. Điều kiện phát gợi ý vẫn đóng. |

## Bộ đọc và điều kiện phát

- Bộ đọc dùng chữ ký pixel của từng ô, mốc camera và định danh chủ bàn. Profile sân đối thủ xoay 180° sang hệ tọa độ của chủ bàn. Dùng `opponent_board`, `self.board` và tọa độ của `tft.vod.input.v1`. Ô trống có chữ ký dương tính. Crop bị che, khớp mơ hồ hoặc ngoài profile giữ trạng thái chưa biết. Bậc sao và đồ chưa đo.
- Thu nhận dữ kiện khi đang scout. Một lần đổi ô cần hai roster đủ 28 ô, tướng xuất hiện đúng một lần, ô nguồn được thấy trống sau và ô đích được thấy trống trước. Cache theo trận, vòng và đối thủ, có hạn 12 giây. Đổi đối thủ, lao vào combat, bằng chứng bị che hay worker trả muộn không được dùng để phát dữ kiện cũ. So sánh lại cùng bàn không tăng `stateRevision`. Worker chỉ được phát khi vẫn ở sân mình, trong planning, với bằng chứng mới nhất.
- Luật đã chấm áp dụng cho Galio ở hàng trước khi Varus của đối thủ vừa đổi vị trí ở hàng sau. Đích là ô cùng hàng kề Galio, đã xác nhận trống, theo hướng cột Varus chiếu qua chiều sân. Gợi ý mang tên quân, hai ô, đối thủ, lý do và PTS của bằng chứng. Điều kiện sử dụng là nếu gặp chính đối thủ vừa scout. Pilot không dự báo cặp đấu.
- Nhãn chỉ được nạp khi chấm. Profile thật chỉ đủ đọc một phần bàn. Fixture dương dùng nền VOD và ô được tô theo kịch bản kiểm thử. Đo độ trễ ở đây chưa đại diện cho nhận dạng đội hình đầy đủ trên VOD thật, hay chuyển động ngắn trong lúc tướng đang đổi ô. [Bộ đọc](../../scripts/set19_board.py) · [Cache và luật](../../src/replay/scoutBoard.js)

## Kết quả replay 1×

| Ca | Số mẫu và kết quả | p50 / p95 |
| --- | --- | --- |
| Un33d, scout lặp và ảnh che | 1.800 mẫu bàn. Chủ bàn, tướng và ô đều đúng 2/2. Bốn mốc âm không xuất roster. 0 revision scout, 0 gợi ý xếp cờ, 0 gợi ý khi guard đóng. | 4 / 8 ms từ PTS ảnh tới bản ghi bàn, n = 2. |
| Fixture 444 frame, cùng bàn rồi đổi ô | 1 revision đúng, 0 revision sai, 1 gợi ý xếp cờ, 0 gợi ý khi scout hoặc guard đóng, 0 gợi ý lặp sau scout cùng bàn. | Đổi ô 2 / 2 ms từ frame đổi, n = 1. Gợi ý 105 / 105 ms từ khi guard mở, n = 1. |

Trong fixture, Varus của `opponent-fixture` đi từ (0,1) ở PTS `48896` sang (0,5) ở PTS `58368`, time base 1/15360. Camera về sân mình ở frame 270, guard mở ở 273 và gợi ý phát từ mẫu 279, PTS `71424`. Đề xuất dịch Galio từ (3,4) sang (3,3). Ca Node cố định thứ tự worker phát 0 gợi ý từ dữ kiện bị thay thế. Trên clip thật, cả bốn mốc âm được đối chiếu trực tiếp với ảnh. Kiểm toàn bộ thời điểm phát dùng timeline của detector. Fixture kiểm thêm thời điểm phát theo các khoảng đã dựng độc lập.

Không bỏ mẫu detector bàn ở hai lượt. Ở Un33d, 968 frame không đọc do ngữ cảnh đóng, 619 chưa rõ chủ bàn, 147 thiếu chữ ký xác nhận và 66 đọc được một phần bàn. OCR HUD trả 299/300, bỏ 1 do trễ nhịp và guard loại 227 mẫu đã trả, chủ yếu lúc chuyển sân hoặc scout. Fixture trả 74/74, không bỏ nhịp, guard loại 46 mẫu đã trả, gồm 31 đang scout, 7 từ trước khi mở lại, 5 chuyển cảnh, 2 detector quá hạn và 1 đang xác nhận. Tệp JSONL và script chấm giữ từng lý do và số đếm. Cả hai lượt phát đúng một gợi ý roll trong planning. [Trình chấm](../validation/set19-scout/score.py) · [Trình dựng fixture](../validation/set19-scout/make-smoke.py)

### Hồi quy kinh tế

Chạy 1× với Rust guard, OCR stride 6. Ba ca shop dùng chế độ kinh tế hiện có và giao dịch đã gắn nhãn. Ca XP dùng cùng clip với roll miễn phí và fixture XP riêng. Các lượt đo chạy với runtime `62b4d5be3c929d683c9395526bc98e896b18c986`.

| Ca | Đúng trước / còn hiệu lực / có nhãn | OCR nhận / dự kiến, bỏ nhịp, guard loại | p50 / p95 từ ảnh tới gợi ý |
| --- | ---: | --- | --- |
| Mua Varus giá 1 | 1 / 0 / 1 | 100/100, 0, 15 | 127 / 127 ms, n = 1 |
| Roll miễn phí | 1 / 1 / 1 | 200/200, 0, 39 | 57 / 71 ms, n = 18 |
| Roll 2 vàng | 1 / 1 / 1 | 100/100, 0, 12 | 55 / 67 ms, n = 4 |
| Mua XP giá 4 | 7 / 1 / 7 | 198/200, 2, 49 | 62 / 72 ms, n = 7 |

Các mốc trên ghi 0 gợi ý cũ sau giao dịch. Gợi ý Varus đã hết hiệu lực trước lúc mua. Frame 516 vẫn từ chối vì tooltip che bench. Hai ca roll thu hồi gợi ý sau lần đổi shop, cách mốc gốc lần lượt 19 ms và 17 ms. Sáu gợi ý XP đã bị thu hồi khi trạng thái kinh tế đổi. Hai mẫu XP bỏ do trễ nhịp. Trong 49 mẫu guard loại, 22 do shop bị che, 13 do đổi phiên bản shop, 11 do kinh tế đổi, 2 chụp trước khi shop hiện lại và 1 hết hạn trước lúc phát.

Kiểm thử cuối đạt Node 249/249, Python 63/63 và Rust 10/10. Rust release build thành công. Môi trường đo dùng Node 24.22.3, Python 3.12.14, Rust 1.100.1, FFmpeg 7.1.5 và Tesseract 5.5.0. Python kiểm schema Draft 2020-12 của sáu snapshot chiếu từ nhãn, cùng roster được xuất trong hai replay. Các ca Node kiểm lần scout giống nhau, đổi đối thủ, dữ kiện quá hạn, mẫu đến muộn, ô che, trùng tướng, combat dưới hiệu ứng chuyển cảnh và bằng chứng đích chỉ đến sau khi gợi ý kinh tế đã dùng revision.

## Chạy lại

Chạy từ gốc repo, với Node, Python 3.11 trở lên, Pillow, NumPy, jsonschema, FFmpeg/FFprobe, Tesseract tiếng Anh, yt-dlp, curl và Rust. Lưu các tệp chạy vào một thư mục tuyệt đối ngoài Git. `verify-source.py` lấy đúng các segment 1080p60 từ nguồn công khai, kiểm SHA-256 rồi trích lại ảnh đã khóa. Nếu playlist hết hạn, đặt bản lưu `scout.mp4` có SHA-256 trong bảng vào thư mục chạy. Media và log của lượt này ở `/workspace/scratch/tft-set19-scout`. [Trình khôi phục](../validation/set19-scout/verify-source.py) · [Bộ khôi phục ca kinh tế và ZIP ảnh](set19-shop-freshness.md#chạy-lại)

```bash
run=/workspace/scratch/tft-set19-scout
economy=/workspace/scratch/tft-set19-freshness/media
mkdir -p "$run/final-xp"
cargo build --locked --release --manifest-path rust/shop-change/Cargo.toml
python3 docs/validation/set19-scout/verify-source.py "$run"
python3 docs/validation/set19-scout/make-smoke.py "$run"
python3 - "$run/combined.json" <<'PYTHON'
import json
from pathlib import Path
import sys

base = Path("src/data/fixtures/set19-live-game2/auto-context-config.json").resolve()
config = json.loads(base.read_text())
for key in ("roll", "xp"):
    config[key] = str((base.parent / config[key]).resolve())
config["positioning"] = {"unitId": "galio", "opponentUnitId": "varus"}
Path(sys.argv[1]).write_text(json.dumps(config))
PYTHON

for mode in real smoke; do
  video="$run/scout.mp4"
  profile=scripts/hud-campaign/un33d-2946880569-scout-pilot.json
  if [ "$mode" = smoke ]; then
    video="$run/smoke/smoke.mp4"
    profile="$run/smoke/board-profile.json"
  fi
  OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js --video "$video" \
    --profile scripts/hud-campaign/un33d-2946880569-game2-combined-1080p.json \
    --scout-profile "$profile" --config "$run/combined.json" --auto-context \
    --combined-pilot --stride 6 --max-age-ms 450 > "$run/scout-$mode-release.jsonl"
  python3 docs/validation/set19-scout/score.py "$mode" "$run/scout-$mode-release.jsonl" --schema
done

OMP_THREAD_LIMIT=1 python3 scripts/benchmark-set19-shop-freshness.py run \
  --media-dir "$economy" --output-dir "$run/economy-release" buy free paid
cat > "$run/xp-manifest.json" <<'JSON'
{"xp":{"video":"free.mp4","profile":"un33d-2946880569-game2-1080p.json","fixture":"set19-live-game2","config":"hud-config.json","config_fixture":"set19-live-xp","actions":["buy_xp"]}}
JSON
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js --video "$economy/free.mp4" \
  --profile scripts/hud-campaign/un33d-2946880569-game2-1080p.json \
  --config src/data/fixtures/set19-live-xp/hud-config.json --planning-clip --xp-pilot \
  --stride 6 --rust-shop-guard > "$run/final-xp/xp-1.jsonl"
python3 scripts/benchmark-set19-shop-freshness.py summarize \
  --manifest "$run/xp-manifest.json" "$run/final-xp/xp-1.jsonl"

npm test
TFT_SET18_ART_ZIP="$economy/set18-art.zip" python3 -m unittest discover -s scripts -p 'test*.py'
cargo test --locked --manifest-path rust/shop-change/Cargo.toml
```
