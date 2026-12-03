# Kiểm định tọa độ và ca đổi ô thật Set 19

Bộ kiểm định bắt đầu từ holdout `34f58c8275b619dc1bd4c25378498a51dc275237` và đối chiếu pilot `124a7a6d380f78bfb9f351fcf7c43780d44ff454`. Các nhãn cũ trong `holdout.json` được giữ nguyên để audit. Nhãn mới cũng dùng hệ gốc đó. Cả hai clip mới lấy từ Twitch k3soju `2947165302`, cùng VOD có bảng tộc Set 19. Patch 19.1 được suy luận từ nội dung và lịch phát hành, chưa thấy số build trong client. [VOD k3soju](https://www.twitch.tv/videos/2947165302) · [Riot 19.1](https://teamfighttactics.leagueoflegends.com/en-us/news/game-updates/teamfight-tactics-patch-19-1/) · [Điều khoản Twitch](https://www.twitch.tv/p/en/legal/terms-of-service/)

## Hệ tọa độ

Cả hai hệ sau cùng đều nhìn từ phía người sở hữu bàn. Cột 0 ở tay trái người sở hữu, cột 6 ở tay phải. Khi scout và chủ bàn ở đầu xa ảnh, cột 0 hiện ở **bên phải ảnh**. Hàng gốc 0 sát đường giữa và 3 sát hàng chờ. Pilot đánh số từ hàng chờ về đường giữa, nên hàng 3 là hàng trước và hàng 0–1 là hàng sau.

| Điểm xuất phát | Ô xuất cho pilot | Lý do |
| --- | --- | --- |
| Nhãn tay đã theo chiều chủ bàn `(r,c)` | `(3-r,c)` | Chỉ đổi quy ước đánh số hàng. Dùng `ownerToPilot` trong [score.mjs](score.mjs). |
| Ô crop trong profile `rot180` | `(3-r,6-c)` | Chuyển từ chiều ảnh sang chiều chủ bàn một lần. |
| Ô crop trong profile `normal` | `(r,c)` | Crop sân mình đã cùng chiều với chủ bàn. |

Ở profile Un33d, crop Gragas có `(0,6)` và nằm bên phải ảnh, nên cặp đã khóa là pilot `(3,0)`. Áp phép xoay của profile cho nhãn đã theo chủ bàn sẽ lật cột sai. Trong frame 556 của k3soju, Graves ở giữa hàng trước `(0,3) → (3,3)`. Braum đứng lệch bên phải ảnh, chân gần `(1072,268)`, nên nhãn `(2,2) → (1,2)`. Test kiểm điểm Braum bất đối xứng, các góc, một ô lệch cả hàng lẫn cột và hash PNG khi cấp ảnh đã trích. [Profile Un33d](https://github.com/defu2005/TFT/blob/124a7a6d380f78bfb9f351fcf7c43780d44ff454/scripts/hud-campaign/un33d-2946880569-scout-pilot.json) · [BoardReader](https://github.com/defu2005/TFT/blob/124a7a6d380f78bfb9f351fcf7c43780d44ff454/scripts/set19_board.py) · [Luật pilot](https://github.com/defu2005/TFT/blob/124a7a6d380f78bfb9f351fcf7c43780d44ff454/src/replay/scoutBoard.js)

## Hai quan sát Braum trong một lượt scout

| Quan sát | Frame / PTS `1/90000` | Nhãn chủ bàn gốc → pilot | Bằng chứng |
| --- | --- | --- | --- |
| Trước | 288 / `912835440` | `(0,3) → (3,3)` | Braum áo xanh, râu cam và khiên vàng đứng ở ô giữa hàng trước. Ô kế bên trái ảnh còn trống. |
| Sau | 289 / `912836970` | `(0,4) → (3,4)` | Cùng mô hình, khiên và thanh máu ở ô kế bên. Có quầng vàng dưới chân. Ô giữa đã trống và Braum giữ ô mới ở các frame tiếp theo. |

Đối thủ có linh thú nâu đuôi lửa, cấp 8, 58 HP và thanh tên khớp giữa hai ảnh. Camera giữ nguyên sân cỏ đèn xanh. Thanh trên cùng vẫn ghi 4-7 với 1 giây đếm ngược và quái PvE còn đứng yên. Đây là hai quan sát liền nhau trong cùng **một** lượt scout. Tôi rà 14 frame 1080p liên tiếp từ 283 đến 296 trước khi đối chiếu code chấm. Quân áo trắng đỏ đã đổi ô trước cửa sổ này. Cảnh cho thấy một Braum di chuyển giữa hai ô chấm, còn các bản tương tự ở hàng chờ chưa được kiểm kê. [VOD tại khoảng 02:48:00](https://www.twitch.tv/videos/2947165302?t=2h48m0s) · [Catalog Riot](https://ddragon.leagueoflegends.com/cdn/16.23.1/data/en_US/tft-champion.json) · [Manifest Braum](k3soju-braum-move.json)

Ca Braum xác nhận một đổi ô bằng mắt. Hai roster gắn nhãn đều `partial`, nên kỳ vọng tại pilot hiện hành là **0 scoutMove và 0 gợi ý**. Ca này cũng chưa khóa mốc sân mình đủ điều kiện trong planning. Luật gợi ý hiện tại cần quân đối thủ thuộc hàng sau và cần ô đích trống đã xác nhận trên sân mình. Braum ở hàng 3 chỉ chứng minh đường quan sát đổi ô. [Điều kiện pilot](https://github.com/defu2005/TFT/blob/124a7a6d380f78bfb9f351fcf7c43780d44ff454/docs/handoffs/set19-scout-positioning.md)

## Sáu ca và kết quả

Các hàng dưới chạy qua `ScoutBoardCache` của pilot bằng dữ kiện đọc tay. Kiểm thử hình ảnh và dữ kiện lịch sử nằm ở lớp nguồn. Cache và luật gợi ý chạy ở lớp kiểm chứng tiếp theo. Chưa có profile board và trace detector cho các clip k3soju này.

| Ca | Kết quả dữ kiện / cache | Guard hai roster đủ 28 ô |
| --- | --- | --- |
| Xem lại A, frame 556 → 1048 | Graves và Braum giữ ô đã thấy, 0 scoutMove | Chưa đủ |
| Đổi A → B trên cùng kiểu sân | Chủ bàn đổi, 0 scoutMove | Chưa đủ |
| Sao che Sett, frame 614–615 | Bỏ nhận diện ô bị che, 0 scoutMove | Chưa đủ |
| Cảnh đen, frame 532 | Chủ bàn và ô chưa biết, 0 scoutMove | Chưa đủ |
| Bard, round 4-7 tại khoảng 01:31:13 → 01:31:16 | Hàng chờ slot 2 → ô pilot `(1,1)`. Hai lần ghé cùng sân có một lần đổi cảnh xen giữa. Jazz tăng 2 → 3. 0 scoutMove giữa hai ô bàn. | Ngoài phạm vi phép so sánh |
| Braum, round 4-7 tại khoảng 02:48:00 | Một đổi ô bằng mắt, `(3,3) → (3,4)`, 0 scoutMove khi đưa roster partial vào cache | Chưa đủ |

Ca Bard giữ riêng vì chuyển từ hàng chờ lên bàn. Hai vị trí đều thấy rõ và ô đích còn trống trước khi đặt quân. Đồng hồ, linh thú đuôi trắng, cấp 9 / 14 HP và sân mũi tên xanh khớp giữa hai lượt. [VOD tại 01:31:13](https://www.twitch.tv/videos/2947165302?t=1h31m13s) · [Manifest Bard](k3soju-bard-bench.json)

## Tái tạo

Từ gốc nhánh kiểm định, sử dụng Python 3.11+, Node 22+, curl, FFprobe và FFmpeg 7.1.5 để tái tạo đúng hash PNG. Dùng một đường dẫn tuyệt đối đã trỏ tới worktree pilot tại SHA trên. Dữ liệu lớn được ghi vào thư mục tạm.

```bash
d=docs/validation/set19-scout-holdout
run=$(mktemp -d)
pilot=/path/to/pilot-worktree

for name in holdout k3soju-bard-bench k3soju-braum-move; do
  manifest="$d/$name.json"
  python3 "$d/verify.py" --manifest "$manifest" recover "$run/$name.ts"
  python3 "$d/verify.py" --manifest "$manifest" verify "$run/$name.ts" "$run/$name"
  node "$d/replay-labels.mjs" "$manifest" "$pilot" > "$run/$name-labels.jsonl"
  node "$d/score.mjs" "$manifest" "$run/$name-labels.jsonl"
done

TFT_SCOUT_FRAME_556="$run/holdout/frame-000556.png" \
TFT_SCOUT_UN33D_PROFILE="$pilot/scripts/hud-campaign/un33d-2946880569-scout-pilot.json" \
node --test "$d/score.test.mjs"
```

Đã xác minh 40 PNG và PTS trên ba clip. Hai clip mới dùng segment 1080p60 nguyên byte, Bard là `542.ts` và `543.ts` trong khoảng VOD `[5470.833,5490.833)`, Braum là `999.ts` trong `[10075.783,10085.783)`. Manifest chứa SHA-256, stream, time base và hash từng ảnh. Nếu CDN hết hạn, đặt bản lưu khớp SHA-256 tại đích đã chọn.

Khi đã có profile board cho đúng trận, round và arena, chạy replay trong worktree pilot với `--scout-profile`, `--auto-context` và `--combined-pilot` theo bàn giao pilot. Dùng các alias owner từ manifest trong profile. Sau đó đọc JSONL gốc bằng lệnh dưới đây. Scorer yêu cầu đầy đủ các record context và board trong cửa sổ chấm runtime. Tập hợp nhãn tay được đánh dấu `manual-labels`, fixture hồi quy được đánh dấu `synthetic`. Các bài test dựng kiểm đúng một `scoutMove`, kiểm hai roster đủ 28 ô, vị trí, quan sát nguồn, và số lần / thời điểm phát gợi ý. [Lệnh replay của pilot](https://github.com/defu2005/TFT/blob/124a7a6d380f78bfb9f351fcf7c43780d44ff454/docs/handoffs/set19-scout-positioning.md#chạy-lại)

```bash
node "$d/score.mjs" "$d/k3soju-braum-move.json" "$run/braum-runtime.jsonl"
node "$d/score.mjs" "$d/holdout.json" "$run/holdout-runtime.jsonl"
```

## Nhật ký tìm kiếm

| Nguồn | Phạm vi | Kết quả |
| --- | --- | --- |
| k3soju `2947165302` | `04:10–41:40` lượt trước. Lượt này kiểm tiếp các đoạn lấy mẫu 2 Hz `41:40–1:13:26`, `1:13:26–1:41:40`, `1:41:40–2:11:40`, `2:11:40–2:41:40` và `2:41:40–3:10:20`. | Dùng nút quay về và màu sân để khoanh mốc. Lấy 1080p60 ở 50:46, 1:31:10, 2:19:17, 2:47:55, 2:55:39 và 2:57:29. Xác minh Bard và Braum. Một số lần lặp còn lại rơi vào carousel, combat hoặc không thấy quân đổi ô. Lượt dò thưa có thể bỏ lỡ đoạn scout ngắn. |
| Un33d `2946880569` | Thử khôi phục `3810–3840` và rà rộng `3740–4200`. | CloudFront trả 403 do khu vực cho các playlist đã thử. Bàn giao pilot ghi nhận Gragas đứng nguyên ô ở hai lượt scout trong clip 3810–3840. |
| Setsuko `2947013412` và Scarra `2946515910` | Thử playlist để mở rộng nguồn. | CDN trả 403. Danh sách archive công khai qua Twitch cho Dishsoap, robinsongz và BoxBox không trả mục nào trong lượt kiểm tra. |

Bước còn thiếu cho nghiệm thu đầu cuối là một ca có đủ 28 ô ở cả hai lượt, cùng bằng chứng sân mình có thể phát gợi ý, và profile đọc tương ứng. Các clip trên đã khóa ca đổi ô thật ở mức nhìn thấy bằng mắt và giữ các sự kiện ngoài phạm vi guard ở mức dữ liệu phù hợp.
