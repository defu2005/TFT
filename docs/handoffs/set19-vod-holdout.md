# Kiểm định VOD Set 19 cho HUD, shop và giao dịch kinh tế

Hai clip có 37 snapshot và 26 giao dịch đã gắn nhãn. Tập chấm giữ 36 snapshot và 25 giao dịch sau khi loại một nhóm hiệu chuẩn. Setsuko có 11 lượt mua XP ở vòng 4-1. k3soju có 6 lượt mua tướng và 9 lượt roll ở vòng 4-2. Có thêm 10 mốc tooltip, thẻ nhấc lên và HUD hiện lại. [Fixture Setsuko](../../src/data/fixtures/set19-holdout-setsuko-xp/input.json) · [Fixture k3soju](../../src/data/fixtures/set19-holdout-k3soju-shop/input.json)

Bộ đọc giữ nguyên từ `487185c524b3bca359317eff0463c512a4a0f8d0` trên `codex/set19-shop-freshness`. Commit `788613f1340dc92b6cb796bf7ff10e95e22a916e` khóa nhãn, profile và cách chia ban đầu trước lượt OCR đầu tiên. Khi rà lại biên hiệu chuẩn, loại frame 348 cùng frame liền trước 347 của lượt roll k3soju khỏi tập chấm vì frame 348 đã được xem khi định vị hàng HP. Nhãn và profile giữ đúng byte từ commit khóa. [Commit khóa nhãn](https://github.com/defu2005/TFT/commit/788613f1340dc92b6cb796bf7ff10e95e22a916e)

## Nguồn và cách gắn nhãn

| Nguồn | Khoảng HLS tính từ đầu VOD (giây) | Kích thước, FPS, frame | Time base, PTS đầu | SHA-256 |
| --- | --- | --- | --- | --- |
| Setsuko [VOD 2947013412](https://www.twitch.tv/videos/2947013412?t=17m42s) | [1062,700; 1082,700) | 1920×1080, 60, 1200 | 1/90000, `101225970` | `d2299dc30d5edc3f32c4c0e0347cddc76be8b22f3fed88685b4f1c017d7d6c4e` |
| k3soju [VOD 2947165302](https://www.twitch.tv/videos/2947165302?t=12m12s) | [732,116; 752,116) | 1920×1080, 60, 1200 | 1/90000, `71473410` | `d04430d1cad93ef19aac2d30e18381f36eb511ef1c145f4fa040efe31a397a09` |

Mỗi clip gồm hai segment MPEG-TS 1080p60 liền nhau và dùng video stream 1. PTS của từng ảnh giữ nguyên. Mốc quy chiếu về đồng hồ VOD được ước lượng từ đầu segment khai báo trên playlist. Metadata Twitch ghi Setsuko bắt đầu lúc 11:56:00 UTC và k3soju lúc 16:06:43 UTC ngày 02/12/2026, sau thời điểm Riot phát hành 19.1 lúc 19:00 UTC ngày 01/12. Traits trên hình khớp Set 19. Bản nhãn ban đầu suy luận set và patch từ các nguồn này. Lượt kiểm Settings bên dưới xác nhận trực tiếp build cho hai trận. [Ghi chú bản vá Riot](https://teamfighttactics.leagueoflegends.com/en-us/news/game-updates/teamfight-tactics-patch-19-1/) · [Điều khoản Twitch](https://www.twitch.tv/p/en/legal/terms-of-service/)

Setsuko có HUD thấp hơn 8 px, hàng HP ở vị trí thứ hai và nút roll miễn phí trong đoạn được chấm. k3soju có facecam góc phải dưới, hàng HP gần cuối và nút roll 2 vàng. Mỗi profile dùng hình học từ ảnh hiệu chuẩn và kiểm tra bench tại một ô đã chọn. ROI HP gắn với vị trí hàng trong clip. [Profile Setsuko](../../scripts/hud-campaign/setsuko-2947013412-set19-holdout.json) · [Profile k3soju](../../scripts/hud-campaign/k3soju-2947165302-set19-holdout.json)

Đã rà biến động pixel ở vùng kinh tế và shop trên đủ 2.400 frame, đối chiếu PTS giải mã với FFprobe. Mất 9,819 giây cho Setsuko và 9,035 giây cho k3soju, gồm probe và quét. Biến động pixel dùng để tìm ảnh cần xem. Nhãn lấy từ ảnh gốc và cặp frame liền kề quanh từng giao dịch. Giá mua đọc từ ảnh. ID và bậc lấy từ danh mục 19.1 theo tên trên thẻ. Ô có biểu tượng nền trống được ghi riêng với thẻ đang nhấc còn đọc được tên. [Catalog](../../src/data/set19-hud.json) · [Hợp đồng schema](../vod-input-schema.md)

- Setsuko dùng frame 0, 288 và 294 để căn. Holdout gồm 16 frame stride 6 trong khoảng 330–492. Các lượt XP nhìn thấy lần đầu ở frame 356, 363, 373, 395, 403, 412, 421, 429, 437, 456 và 484. Frame 484 hiện cấp 8 và `3/60`. Mẫu số hiển thị đổi thành `68` ở frame 489. Tooltip che ô bench 8 ở các mốc 345 và 475. Ô hiện lại ở frame 464 và 489. [Danh sách frame và nhãn bench](../../src/data/fixtures/set19-holdout-setsuko-xp/validation.json)
- k3soju dùng frame 240 để căn vùng và làm chữ ký. Cặp 347–348 cũng thuộc hiệu chuẩn. Holdout gồm 20 frame stride 6 trong khoảng 318–1134. Roll holdout ở frame 494, 574, 651, 727, 793, 867, 988 và 1132. Mua tướng ở frame 401, 535, 555, 616, 775 và 1076. Tooltip kỹ năng che một phần bench ở frame 386–400 và 526–534. Thẻ nhấc che vàng ở frame 391 và 528. [Danh sách frame và nhãn bench](../../src/data/fixtures/set19-holdout-k3soju-shop/validation.json)

Các frame bằng chứng trước và sau mỗi giao dịch nằm trong cùng tập với nhau. Chỉ các snapshot stride 6 được tính điểm OCR. Nhãn bench ghi ô thấy trống hoặc có quân, còn danh tính, sao và đồ chưa được kiểm kê. Các ảnh hiệu chuẩn và bằng chứng có checksum trong fixture. Lượt rà bổ sung xác nhận đủ chín ô bench ở k3soju frame 492, PTS `72211410`. Ô ngoài cùng bên trái có một quân. Tám ô còn lại trống, linh thú xuất hiện riêng ở phía trước hàng chờ. Sáu ảnh Setsuko trước thao tác XP giữ nhãn bench một phần do tooltip ở giữa.

## Kết quả trên bộ đọc hiện tại

Mỗi ô trong bảng ghi **đúng / có nhãn** và **có kết quả / có nhãn**. Các trường tham chiếu bị che hoặc mơ hồ được đếm riêng. Một shop đầy đủ yêu cầu cả năm ô khớp theo vị trí, gồm trạng thái trống hoặc đủ ID, bậc và giá. Ca Kai’Sa nhấc thẻ có giá tham chiếu mơ hồ, nên nằm ngoài mẫu số shop đầy đủ.

| Trường | Setsuko đúng · có kết quả | k3soju đúng · có kết quả |
| --- | ---: | ---: |
| Vàng | 16/16 · 16/16 | 19/19 · 19/19 |
| HP | 5/16 · 5/16 | 20/20 · 20/20 |
| Cấp | 16/16 · 16/16 | 20/20 · 20/20 |
| XP hiện tại | 14/16 · 14/16 | 12/20 · 12/20 |
| Ngưỡng XP | 14/16 · 14/16 | 12/20 · 12/20 |
| Stage | 15/16 · 15/16 | 20/20 · 20/20 |
| Round | 15/16 · 15/16 | 20/20 · 20/20 |
| Giá nút roll | 16/16 · 16/16 | 19/20 · 19/20 |
| Kiểu ô shop | 80/80 · 80/80 | 97/100 · 98/100 |
| ID tướng | 80/80 · 80/80 | 88/91 · 88/91 |
| Bậc tướng | 80/80 · 80/80 | 88/91 · 88/91 |
| Giá mua | 80/80 · 80/80 | 85/90 · 85/90 |
| Ô thực sự trống | 0 mẫu | 9/9 · 9/9 |
| Shop đủ năm ô | 16/16 · 16/16 | 14/19 · 14/19 |
| Timer | 0/16 · 0/16 | 0/20 · 0/20 |

Có 1/171 ô có tướng bị nhận nhầm thành ô trống. Mẫu vàng bị thẻ che ở k3soju frame 528 trả `null`. Hai mẫu thấy bench ô 8 trống ở Setsuko đều được nhận ra. Cả 14 mẫu che ô này đều không báo trống. k3soju nhận đúng 7/8 mẫu bench ô 2 trống và không báo trống ở 12 mẫu thấy quân trong ô. Bộ đọc hiện tại chưa xuất timer.

| Replay 1×, stride 6 | Mẫu trả về / kế hoạch | Mẫu bỏ | p95 nhận dạng | Thời gian toàn lượt |
| --- | ---: | ---: | ---: | ---: |
| Setsuko | 200/200 | 0 | 65,39 ms | 24,786 s |
| k3soju | 200/200 | 0 | 72,66 ms | 24,336 s |

p95 lấy hạng 95% làm tròn lên từ `recognitionLatencyMs` trên tất cả mẫu trả về. Bảng đúng và độ bao phủ dùng 36 snapshot đã khóa nhãn trong holdout. Giao dịch dùng làm mốc bằng chứng và kiểm định theo frame. Lượt OCR này đo trạng thái HUD, còn bộ phát hiện giao dịch và quyết định coach chưa được chấm.

### Hạng mục runtime có bằng chứng

| Clip, frame, PTS | Ảnh gốc | Bộ đọc hiện tại |
| --- | --- | --- |
| Setsuko 432, `101873970` | HP 82 và XP 51/60 hiện rõ, tooltip nằm trên bench. | Cả HP và XP trả `null`. Đây là một trong 11 mẫu thiếu HP của clip. |
| k3soju 396, `72067410` | Kai’Sa còn thấy trên thẻ nhấc, nền ô trống xuất hiện tạm thời. Thẻ về chỗ ở 397 và mua ở 401. | Ô 3 bị nhận nhầm là trống. |
| k3soju 498, `72220410` | Miss Fortune ô 3 giá 5 vàng có hiệu ứng sáng của thẻ vàng. | Có ID và bậc, giá `null`. |
| k3soju 528, `72265410` | Miss Fortune và giá 5 còn thấy trên thẻ nhấc. Thẻ che chữ số vàng. | Vàng giữ `null`, ô 3 mất toàn bộ kết quả. |
| k3soju 1134, `73174410` | Vàng 0, nút roll tối vẫn thấy giá 2 và XP hiện 0/68. | Vàng đọc đúng, thiếu giá roll và XP. |

Vấn đề ưu tiên là phân biệt ô đã mua với nền ô trống tạm thời khi kéo thẻ. HP, XP và giá cần tăng độ bao phủ ở các tình huống trong bảng. Bộ này đo hai bố cục và hai vòng của Set 19.1. Chưa có đánh giá cho client live, patch khác hoặc trường hợp hàng HP đổi vị trí trong phần holdout.

## Khôi phục và chạy lại

Media, ảnh, log và kết quả chi tiết nằm ngoài Git tại `/workspace/scratch/tft-set19-holdout/`. Trình khôi phục dùng playlist công khai `1080p60`, lấy đúng segment theo khoảng HLS trong fixture và kiểm SHA-256. Nếu playlist đổi biên hoặc hết hạn, dùng bản media đã lưu có checksum tương ứng. Hai tệp gốc là `xp.ts` và `shop.ts`. [Tiện ích khôi phục và tính điểm](../validation/set19-vod-holdout.py)

~~~bash
# Từ gốc repo, với Python 3.11+, Pillow, FFmpeg, FFprobe,
# Tesseract tiếng Anh, yt-dlp và curl trong môi trường.
out=./captures/set19-vod-holdout
for case in setsuko-xp k3soju-shop; do
  python3 docs/validation/set19-vod-holdout.py "$case" recover "$out"
  python3 docs/validation/set19-vod-holdout.py "$case" evidence "$out"
  fixture="src/data/fixtures/set19-holdout-$case"
  profile=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["profile"])' "$fixture/validation.json")
  media=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["media_file"])' "$fixture/validation.json")
  OMP_THREAD_LIMIT=1 python3 scripts/read-set19-vod-hud.py \
    --video "$out/$media" --profile "$profile" --stride 6 > "$out/$case-10hz.jsonl"
  python3 docs/validation/set19-vod-holdout.py "$case" score "$out/$case-10hz.jsonl"
done
~~~

Đã kiểm cả hai fixture bằng Draft 2020-12, kiểm tham chiếu, hash ảnh, PTS của snapshot và giao dịch, cặp frame liền kề và sự tách biệt của hai tập. Các lệnh đo dùng Python 3.12.14, FFmpeg 7.1.5 và Tesseract 5.5.0.

Đã tải lại cả hai clip trong thư mục mới và xác minh 104 ảnh PNG theo hash fixture. yt-dlp báo 403 ở bước metadata phụ khi tải lại, nhưng playlist 1080p60 và segment gốc vẫn tải được. Bộ kiểm thử hiện tại đạt 225/225 Node và 26/26 Python.

## Xác minh build client

Cả hai VOD hiện build `rls-19.1.0.6064718.Set19.Shipping.live` ở góc dưới trái của Settings. Sau khi Settings đóng, ảnh leaderboard có cùng bảy tên và chân dung đối thủ như clip holdout. Build áp dụng cho cả trận và được lưu trong provenance, kể cả khi người chơi mở Settings sau thời điểm lấy mẫu.

| VOD | Settings | Leaderboard cạnh Settings | Mốc đối chiếu trong holdout |
| --- | --- | --- | --- |
| [k3soju](https://www.twitch.tv/videos/2947165302?t=17m15s) | 17:15, PTS `98732970` | 17:19, PTS `99092970` | Frame 492, PTS `72211410` |
| [Setsuko](https://www.twitch.tv/videos/2947013412?t=39s) | 00:39, PTS `9092970` | 00:47, PTS `9812970` | Frame 354, PTS `101756970` |

Mỗi tệp `patch-build.json` giữ SHA-256 của clip và ảnh, biên segment 1080p60, mốc gốc, chuỗi build và danh sách tên đối chiếu. `input.json` trỏ đúng hai ảnh đó dưới dạng tham chiếu ngoài clip, giữ PTS của clip holdout độc lập. Có thể tải lại bằng `patch-recover` hoặc đặt sẵn media khớp SHA trước khi chạy `patch-evidence`.

```sh
out=./captures/set19-vod-holdout
for case in setsuko-xp k3soju-shop; do
  python3 docs/validation/set19-vod-holdout.py "$case" patch-recover "$out"
  python3 docs/validation/set19-vod-holdout.py "$case" patch-evidence "$out"
done
```
