# Holdout VOD Set 19 cho guard đủ 28 ô

Base `ea574d9e94293172368471d98bc7de148284e553`. Pilot đối chiếu tại `124a7a6d380f78bfb9f351fcf7c43780d44ff454`. Nguồn khóa là VOD k3soju `2947165302`. Có 20 ảnh gốc trong ba cửa sổ, bốn ca mới và chưa có cặp đủ guard 28 ô. Ca Graves cho thấy ba vị trí trong planning cùng round và cùng chủ bàn. Vị trí giữa nằm ở hàng sau, vị trí cuối nằm ở hàng kế hàng trước. Bằng chứng không đủ để khóa cặp ô trống trước và sau. Chưa khóa được ca Varus hàng sau và Galio có ô đích trống khi camera về nhà. [VOD](https://www.twitch.tv/videos/2947165302) · [Bàn giao pilot](https://github.com/defu2005/TFT/blob/124a7a6d380f78bfb9f351fcf7c43780d44ff454/docs/handoffs/set19-scout-positioning.md)

## Bảng ứng viên đã khóa

Frame là chỉ số từ 0 trong clip ghép nguyên segment. Các clip có time base `1/90000` và video 1080p60. Số ô đã biết gồm ô thấy trống và ô nhận diện được quân đứng trên bàn.

| Ứng viên | Cửa sổ scout và mốc về | Kết quả đã xác minh và điều kiện còn thiếu | Kỳ vọng cache / gợi ý |
| --- | --- | --- | --- |
| Graves, sân vòng cổng xanh, round 2-6 | `720–750` và `795–810`. Các mốc `720 / 201062970` → `750 / 201107970` → `800 / 201182940`. Về nhà `840 / 201242970`. | Hai lần thấy chủ bàn cấp 4, 90 HP, cùng tên và sân, planning còn 3 → 2 giây. Súng nước xanh vàng, áo Beach Pop, cùng trang bị. Nhãn gốc `(0,4) → (2,2) → (1,1)`, pilot `(3,4) → (1,2) → (2,1)`. Frame 750 thấy Graves ở hàng sau và quân lớn hồng trắng tại vùng đích của frame 800. Frame 800 còn vòng sáng ở ô xuất phát frame 720 và hiệu ứng gần ô giữa frame 750. Có lần lượt 20/28, 21/28 và 21/28 ô đã biết. Sân mình frame 840 hiện `0/4`, nên thiếu Galio. | 0 / 0 |
| Scout lại sân nhạc xanh, round 4-5 | `210–240` và `570–600`. Cặp `210 / 280037970` → `600 / 280622970`. Về nhà `810 / 280937970`. | Cùng chủ bàn cấp 7, 36 HP, cùng linh thú và thanh tên. Braum giữ ô gốc `(2,3)`, pilot `(1,3)`. Các ô gần hiệu ứng xanh và các quân phía sau chưa có danh tính hoặc chân rõ. 20/28 ô đã biết ở mỗi mốc. Sân nhà về đúng round với shop và 4 giây đếm ngược, chưa khóa danh tính Galio và ô cạnh theo hướng đích. | 0 / 0 |
| Đổi từ sân nhạc xanh sang sân rồng cam, round 4-5 | `570–600` và `660–690`. Cặp `600 / 280622970` → `660 / 280712970`. Về nhà `810 / 280937970`. | Hai chủ sân khác nhau, cấp 7 / 36 HP rồi cấp 8 / 22 HP. Bỏ frame 630 vì thanh tên và HP của lượt trước còn chồng lên sân cam. 20/28 và 17/28 ô đã biết. | 0 / 0 |
| Quân xuất hiện ở bench sân vàng dải đỏ, round 5-4 | `1000–1105`. Cặp `1050 / 3195416970` → `1090 / 3195476910`. Camera về sân nhà `1220 / 3195671940`. | Cùng chủ bàn cấp 8, 5 HP và cùng sân. Frame 1090 hiện một quân ở hàng chờ sát mép phải. Ô nguồn, danh tính và nguồn thao tác còn thiếu bằng chứng. 21/28 ô bàn đã biết ở cả hai ảnh. Frame 1220 đã sang 5-5 và còn lớp thanh máu của đối thủ. | 0 / 0 |

[Manifest 2-6](k3soju-portal-26.json) · [Manifest 4-5](k3soju-two-owners-45.json) · [Manifest 5-4](k3soju-gold-bench-54.json)

Đọc các ảnh và lập nhãn trước khi sinh trace từ cache. Mỗi ảnh có ba tập ô rời nhau `units`, `empty_cells`, `unknown_cells`. Chúng phủ 28 ô trên hệ tọa độ chủ bàn. Trạng thái chưa biết bao gồm ô bị hiệu ứng che, ô có quân nhưng chưa khóa danh tính, và ô sân mình chưa hiệu chuẩn được tâm. `ownerToPilot(r,c)` chuyển thành `(3-r,c)`. Khi đối thủ đứng ở đầu xa ảnh, cột chủ bàn 0 nằm bên phải ảnh. Bước chuyển hướng camera đã nằm trong nhãn gốc. [Quy ước và ảnh kiểm](real-move-validation.md#hệ-tọa-độ)

Set 19 được nhận diện qua tộc và cửa hàng trong ảnh. Patch 19.1 là suy luận từ ngày phát sóng và bản vá Riot. Chưa thấy chuỗi phiên bản client trong các cửa sổ đã khóa. [Bản vá Riot](https://teamfighttactics.leagueoflegends.com/en-us/news/game-updates/teamfight-tactics-patch-19-1/) · [Danh mục tướng Riot](https://ddragon.leagueoflegends.com/cdn/16.23.1/data/en_US/tft-champion.json)

## Nhật ký rà nguồn

| Nguồn và khoảng HLS tính bằng giây | Mức rà và kết quả |
| --- | --- |
| k3soju `2947165302`, `250–11420` | Tận dụng lượt dò 2 Hz trước đó. Trích lại 60 fps ở `1849.866–1859.866` và đoạn kế, `1869.866–1881.050` và đoạn kế, `1973.050–1984.833` và đoạn kế, `2160–2180`, `3046–3066`. Đoạn 2-3 cho thấy nhiều lượt nhìn cùng sân với biến động hiệu ứng và không xác nhận được đổi cột hàng sau. Khóa các cửa sổ 2-6 và 4-5. |
| k3soju `11420–19000` | Dò 3 Hz theo vùng nút về sân, so các khung có nền sân gần nhau. Trích lại 60 fps quanh `11837–11850`, `17300–17318`, `18375–18390`. Cụm đầu có hoạt ảnh chuyển vào combat, cụm 17300 là nhiều lượt lướt sân ở đầu trận, cụm 18375 chưa có bằng chứng cho một lần đổi cột hàng sau. |
| k3soju `19000–28500` | Dò 3 Hz. Trích lại `26082.300–26112.300` ở 60 fps. Round 3-6 đổi qua hai chủ sân cỏ và sân khác. Các lần trở lại sân cỏ có chân dung, bàn và quân nhìn thấy khớp giữa các frame 860 và 1040, còn khác biệt lớn đầu clip nằm ở lần đổi chủ bàn. |
| k3soju `28500–39704.416` | Dò 3 Hz đến cuối VOD. Trích `35425.100–35455.100` và `37550.900–37570.900` ở 60 fps. Cửa sổ đầu có quân xuất hiện trên bench. Cửa sổ sau có nhiều lượt scout round 4-6 và các lượt đổi chủ sân. |
| Un33d `2946880569`, Setsuko `2947013412`, Scarra `2946515910` | Thử lại playlist CDN đã biết. CloudFront trả 403. Các cửa sổ Un33d `3810–3840` và `3740–4200` còn thiếu nguồn phục hồi trong Cloud này. |

Tần số 2–3 Hz dùng để khoanh cửa sổ, có thể bỏ qua các lần lướt sân ngắn, cảnh không hiện nút về hoặc chuyển động ngoài vùng so ảnh. Phần mở đầu `0–250` không thuộc lượt dò. Các cửa sổ đã chọn sử dụng MPEG-TS nguyên byte từ rendition 1080p60 và giữ timestamp nguồn.

## Tái tạo và chấm

Chạy từ gốc nhánh kiểm định với Python 3.11+, FFmpeg/FFprobe 7.1.5, Node 22+ và một worktree của pilot. Lệnh giữ toàn bộ video, PNG và JSONL trong thư mục tạm. Nếu CDN hết hạn, đặt bản clip có đúng SHA-256 của manifest tại đường dẫn đích.

```bash
set -eu
d=docs/validation/set19-scout-holdout
run=$(mktemp -d)
pilot=/path/to/pilot-124a7a6

for name in k3soju-portal-26 k3soju-two-owners-45 k3soju-gold-bench-54 holdout; do
  manifest="$d/$name.json"
  python3 "$d/verify.py" --manifest "$manifest" recover "$run/$name.ts"
  python3 "$d/verify.py" --manifest "$manifest" verify "$run/$name.ts" "$run/$name"
  if [ "$name" != holdout ]; then
    node "$d/board-audit.mjs" "$manifest"
  fi
  node "$d/replay-labels.mjs" "$manifest" "$pilot" > "$run/$name-labels.jsonl"
  node "$d/score.mjs" "$manifest" "$run/$name-labels.jsonl"
done

TFT_SCOUT_FRAME_556="$run/holdout/frame-000556.png" \
TFT_SCOUT_UN33D_PROFILE="$pilot/scripts/hud-campaign/un33d-2946880569-scout-pilot.json" \
node --test "$d/"*.test.mjs
```

Đã xác minh 40 ảnh, gồm 20 ảnh mới và 20 ảnh từ holdout trước, cùng bốn hash clip. Tám ca qua cache pilot, mỗi ca có 0 đổi ô và 0 gợi ý. 14 bài test Node pass. Trace trên được sinh từ nhãn tay qua cache pilot. Kiểm thử Varus có hai roster đủ 28 ô là fixture tổng hợp. Chấm runtime cần profile board cho đúng trận, round, chủ sân và các record context / board liên tục trên cửa sổ chấm. Khi phiên tích hợp có JSONL gốc, dùng lệnh sau với manifest tương ứng. [Cách chạy pilot](https://github.com/defu2005/TFT/blob/124a7a6d380f78bfb9f351fcf7c43780d44ff454/docs/handoffs/set19-scout-positioning.md#chạy-lại)

```bash
node "$d/score.mjs" "$d/k3soju-two-owners-45.json" "$run/k3soju-45-runtime.jsonl"
```
