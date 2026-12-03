# Replay realtime nội bộ Set 19

Luồng dev nhận file chú thích `tft.vod.input.v1` và phát gợi ý JSONL theo PTS ở tốc độ 1×. Lớp replay dùng engine quyết định hiện có. Các gợi ý là một thao tác mỗi lần, gồm mua một tướng, roll một lượt hoặc mua XP một lần.

## Chạy thử

```bash
node scripts/replay-set19-realtime.js --demo
```

Demo tổng hợp phát lần lượt gợi ý mua ô 1, roll một lượt và mua XP. Dùng `--speed 0` để chạy qua các mốc ngay khi kiểm thử. Demo dùng bảng odds dựng sẵn để kiểm luồng. Khả năng phân tích Set 19 thật cần hồ sơ patch đã đối chiếu và video có chú thích.

```bash
node scripts/replay-set19-realtime.js --input input.json --config config.json --max-age-ms 250
```

- `input.json` theo [schema đầu vào VOD](vod-input-schema.md). Set, patch, view, phase và trạng thái kinh tế cần có chứng cứ. Đối chiếu file với media và schema ở khâu chuẩn bị trước khi phát.
- `config.json` cần `set: "19"`, `patch`, `dataKind` khớp input, `profile` theo định dạng `profileFile.js` với bảng odds, pool, số tướng theo bậc và một mục patch trùng khớp. Lấy mẫu hình dạng từ `config` trong `src/data/fixtures/set19-replay.demo.json`.
- `priorities` là ánh xạ ID tướng sang điểm ưu tiên do người review chọn. Mua cần giá, bậc, ID tướng trong shop và kiểm kê đầy đủ board/bench. Khi cấu hình chỉ ưu tiên một tướng, replay có thể mua dù vài quân đang sở hữu chưa rõ danh tính, nếu đã đọc đủ sao, bench còn chỗ và tổng số bản tối đa của tướng đó vẫn dưới 9. Số bản chưa rõ danh tính không được tính vào điểm chiến thuật. Giá và bậc độc lập.
- `rollContext` là ánh xạ ID snapshot sang giả định roll cụ thể của mốc. Trường `mode: "ordinary"` chỉ dùng khi cấu hình đang kiểm tra shop thường. `copiesLeft` và `champsAtCost` là giả định của người review, hiện rõ trong đầu ra. Shop có ô hoặc offer chưa xác định sẽ bỏ gợi ý roll. Cơ chế Unlockables vẫn cần được mô hình hóa.
- Mặc định roll cần xác nhận danh tính toàn bộ board và bench. Kịch bản `rosterMode: "bench_space_only"` có thể thử roll với đúng một mục tiêu cấu hình, cả năm ô shop đã rõ và bench đã kiểm kê đủ vị trí, số sao và còn chỗ. Kết quả ghi chế độ thử này trong `assumptions`.
- Gợi ý roll từ VOD cần `self.reroll_price` có bằng chứng cùng frame. Replay hỗ trợ giá 0 và 2 vàng, mỗi gợi ý áp dụng cho một lượt. Khi giá chưa xác minh hoặc nằm ngoài hai mức này, replay bỏ phương án roll.
- Mua XP dùng lượng XP còn thiếu đã quan sát. Ở patch 19.1, cấp 7 cần thấy ngưỡng 60 XP. Cấp khuyên mua do heuristic hiện tại của engine chọn.
- Đặt `levelUpReserveGold` trong config hoặc dùng `--level-up-reserve-gold GOLD` để thử ngân sách lên đúng cấp kế tiếp. Replay tính `ceil(XP còn thiếu / 4)` lượt mua, mỗi lượt 4 vàng. Engine cho xét mua XP nếu số vàng đủ chi phí này cộng mức dự trữ. Gợi ý vẫn là một lượt, kèm số lượt và chi phí còn thiếu cùng số vàng dự kiến sau khi lên cấp. Cấu hình bỏ trống dùng ngưỡng vàng cũ.
- Bộ đọc ảnh hỗ trợ XP riêng bằng `--xp-pilot`. Dùng config `src/data/fixtures/set19-live-xp/hud-config.json`; config này chỉ bật XP, đặt dự trữ heuristic 20 vàng và ghi ngưỡng quan sát patch 19.1 là cấp 7: 60 XP, cấp 8: 68 XP. Các ngưỡng đến từ fixture Un33d có nhãn, không phải bảng client Riot đã xác minh. Có thể đổi mức dự trữ bằng `--level-up-reserve-gold GOLD`.
- `--planning-clip` là xác nhận thủ công rằng toàn đoạn đang xem góc nhìn người chơi và ở pha chuẩn bị. Set/patch được xác nhận từ config/catalog đã ghim. Từng mẫu phải có cùng frame đọc được HUD, vàng, cấp, XP, stage/round và `hudDetected`; bộ OCR hiện không tự phân loại góc nhìn hay pha. Nếu XP thiếu, vượt ngưỡng, sai ngưỡng đã cấu hình hoặc mẫu quá cũ, adapter bỏ qua với lý do cụ thể. Một gợi ý sống tối đa theo đồng hồ replay; thay đổi XP/cấp/vàng/round thu hồi gợi ý. HUD mới hơn cũng chặn OCR cũ về muộn.
- `suggestion` thay gợi ý trước và có `validUntilMediaMs`, theo đồng hồ clip. `invalidate` thu hồi gợi ý khi hết hạn hoặc có event thay đổi trạng thái. `abstain` thay gợi ý cũ và giải thích trường dữ liệu hoặc hành động chưa đủ điều kiện. Mặc định một gợi ý có tuổi tối đa 250 ms theo đồng hồ clip.
- Engine chỉ nhận snapshot hiện tại và bằng chứng đúng frame. Bằng chứng xác minh set/patch có thể đến từ tham chiếu hoặc frame đã xuất hiện. Sự kiện đã gắn nhãn dùng mốc nhìn thấy để thu hồi, chỉ mang loại thay đổi và timestamp vào replay. Nhãn mua thật và kết quả sau hành động nằm ngoài dữ liệu engine chấm.

## Ca mua Varus từ VOD thật

```bash
node scripts/replay-set19-realtime.js \
  --input src/data/fixtures/set19-live-varus/input.json \
  --config src/data/fixtures/set19-live-varus/config.json
```

Đoạn Un33d Set 19 patch 19.1, stage 1-4. Mốc VOD theo playlist là khoảng 09:40–09:50. Snapshot frame 500 có 3 quân trên board, 5 quân trên bench, cả 8 quân đều 1 sao. Config ưu tiên Varus để kiểm chứng đường mua, với bảng odds giới hạn đến cấp 3.

Replay gợi ý mua Varus ô 1 giá 1 vàng tại 8.333 ms theo đồng hồ clip, và thu hồi khi tooltip che bench tại 8.566 ms. Giao dịch thật xuất hiện ở frame 554 tại 9.233 ms, sau khi gợi ý cũ đã bị thu hồi. Fixture dùng nhãn thủ công. Các mốc này kiểm tra đường phát gợi ý và thu hồi, còn độ trễ đọc hình trực tiếp và chất lượng chiến thuật cần phép đo riêng. Clip và ảnh kiểm chứng lưu ngoài Git. [VOD gốc](https://www.twitch.tv/videos/2946880569?t=9m40s)

## Ca mua XP từ VOD thật

```bash
node scripts/replay-set19-realtime.js \
  --input src/data/fixtures/set19-live-xp/input.json \
  --config src/data/fixtures/set19-live-xp/config.json
```

Cùng trận Un33d patch 19.1, stage 4-1. Segment 1080p60 có 600 frame. Trong đoạn được gắn nhãn, cả 11 giao dịch đều giảm 4 vàng và thêm 4 XP, với lượt cuối lên cấp 8. HUD bắt đầu ở cấp 7, 18/60 XP và 67 vàng, kết thúc ở cấp 8, 2/68 XP và 23 vàng. Frame 523 hiện cấp 8 và 2 XP trước khi mẫu số XP cập nhật thành 68 ở frame 526.

Replay gợi ý mua một lượt XP tại năm snapshot trước khi vàng xuống dưới 50. Cả năm gợi ý được thu hồi bởi chính giao dịch trong lúc còn hiệu lực. Sau khi vàng còn 47 ở frame 447, engine dừng phát gợi ý, còn người chơi mua thêm sáu lượt để lên cấp. Kết quả đo luồng replay trên nhãn thủ công. [VOD gốc](https://www.twitch.tv/videos/2946880569?t=25m45s)

Thêm `--level-up-reserve-gold 20` vào lệnh trên để chạy đối chiếu. Chính sách thử nghiệm gợi ý 7 lần trên các snapshot có nhãn, tăng thêm hai mốc. Ở mốc 38/60 XP và 47 vàng, còn 6 lượt mua giá 24 vàng, dự kiến giữ 23 vàng. Ở mốc 58/60 XP và 27 vàng, chỉ cần một lượt giá 4 vàng, dự kiến vẫn giữ 23 vàng. Trong cùng fixture, đặt dự trữ 23 vàng thì vẫn có 7 gợi ý, còn ở mức 24 vàng thì bỏ qua toàn bộ. Mức 20 vàng dùng để thử trên một tình huống. Cần thêm VOD trước khi đánh giá chiến thuật.

## Báo cáo đối chiếu giao dịch

```bash
node scripts/replay-set19-realtime.js \
  --input src/data/fixtures/set19-live-game2/input.json \
  --config src/data/fixtures/set19-live-xp/config.json \
  --level-up-reserve-gold 20 --speed 0 --summary
```

`--summary` trả về số gợi ý, lý do bỏ qua, lý do thu hồi và kết quả từng giao dịch đã gắn nhãn. `matched` yêu cầu một gợi ý còn hiệu lực ngay lúc giao dịch, đúng hành động và giá. Mua tướng còn cần đúng ô shop và đúng ID khi nhãn có ID đã xác minh. Giao dịch sau khi hết hạn, sau khi tooltip đã thu hồi gợi ý hoặc không có gợi ý sẽ ghi `no_active_suggestion`. Các nhãn thiếu hoặc mâu thuẫn về giá hoặc ô shop được báo riêng. Mức trùng hành động dùng để kiểm thử replay theo mốc quan sát, chưa đo chất lượng chiến thuật.

Trong trận thứ hai của cùng buổi phát, Un33d mua 7 lượt XP từ 64 vàng, 34/60 XP và lên cấp 8 với 36 vàng. Ngưỡng 50 vàng khớp 4/7 giao dịch. Mức dự trữ thử nghiệm 20 vàng khớp 7/7. Có 8 gợi ý XP, trong đó một gợi ý hết hạn trước khi snapshot mới thay thế. Cùng đoạn có một lượt roll miễn phí ở frame 666, nút roll ghi 0 vàng và vàng giữ nguyên 30 khi shop đổi. [VOD trận thứ hai](https://www.twitch.tv/videos/2946880569?t=1h00m38s)

## Ca roll 2 vàng từ VOD thật

```bash
node scripts/replay-set19-realtime.js \
  --input src/data/fixtures/set19-live-roll/input.json \
  --config src/data/fixtures/set19-live-roll/config.json --speed 1 --summary
```

Ở stage 4-5, frame 300 có 49 vàng, cấp 8, 82 HP, True Damage 5, cả năm ô shop và bốn chỗ bench trống. Config thử Ekko bậc 3 vì tộc hệ đang hiện, với ưu tiên 20, 12 bản giả định còn lại và 16 tướng cùng bậc trong mô hình shop thường. Ở frame 308, cả năm ô shop đổi, vàng còn 47 và Ekko không xuất hiện. Replay phát một gợi ý roll ở frame 300 và ghi `matched` khi giao dịch xảy ra 133 ms sau theo PTS gốc. Config XP vẫn ghi giao dịch với `no_active_suggestion`. Mục tiêu của streamer, số bản còn lại thực tế và lợi ích chiến thuật của lượt roll chưa được xác nhận. [VOD roll 2 vàng](https://www.twitch.tv/videos/2946880569?t=30m25s)

## Thử bộ đọc HUD trên Set 19

```bash
OMP_THREAD_LIMIT=1 python3 scripts/hud-reader.py --video /path/to/rollout182.mp4 \
  --profile scripts/hud-campaign/un33d-2946880569-1080p.json --interval 0.25
```

Profile này hiệu chỉnh tọa độ cho VOD Un33d 1080p. Sáu ảnh đã gắn nhãn trong hai trận cho kết quả đúng vàng 6/6 và cấp 6/6. Replay clip roll dài 10 giây ở 4 Hz xử lý đủ 40 mẫu. P95 đầu-cuối sau mẫu đầu là 79,98 ms, 0/39 mẫu vượt 250 ms, mẫu đầu mất 285,04 ms. Đây là độ trễ bộ đọc trên Cloud và một clip. Nhịp lấy mẫu 250 ms còn tạo thêm khoảng chờ đến lượt lấy mẫu tiếp theo.

Bộ đọc mặc định dùng danh mục Set 18. Ở frame 300, OCR thô đọc đúng năm tên nhưng đường mặc định gán Draven bậc 5. Dùng đường chạy thử Set 19 bên dưới cho clip này.

### Thử mua XP từ ảnh HUD

```bash
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
node scripts/replay-set19-hud.js --video /path/to/un33d-xp.mp4 \
  --profile scripts/hud-campaign/un33d-2946880569-game1-xp-1080p.json \
  --config src/data/fixtures/set19-live-xp/hud-config.json \
  --planning-clip --xp-pilot --stride 6 > xp-hud-replay.jsonl
```

`--xp-pilot` bật bộ dò đồng bộ theo frame gốc. Thay đổi ảnh trong vùng vàng, cấp hoặc XP thu hồi gợi ý đang hiện và loại mẫu OCR từ trước mốc đó. Xem [đối chiếu hai clip Un33d](handoffs/set19-replay-integration.md).

Đường này chạy 1× theo PTS của video, không đọc nhãn giao dịch trong lúc quyết định. Config mặc định giữ 20 vàng sau khi tính đủ các lượt XP tới cấp kế tiếp; mức này là heuristic thử nghiệm, không phải chiến lược đã tối ưu. `--level-up-reserve-gold` có thể ghi đè mức dự trữ. Khi OCR thấy tooltip che HUD, mẫu không làm mới trạng thái và gợi ý đang hoạt động bị thu hồi. Kết quả mang PTS của ảnh nguồn để đối chiếu sau replay.

### Chạy chung mua, roll và XP

`--combined-pilot` dùng cùng luồng ảnh và bỏ qua hành động không đủ bằng chứng. Cấu hình khai báo thứ tự hành động và khoảng planning theo PTS hoặc người chạy xác nhận một clip planning bằng `--planning-clip`. Xem [cấu hình và phép đo trên clip Un33d](handoffs/set19-combined-pilot.md).

### Từ video đến gợi ý roll ở tốc độ 1×

```bash
node scripts/replay-set19-hud.js --video /path/to/rollout182.mp4 \
  --profile scripts/hud-campaign/un33d-2946880569-1080p.json \
  --config src/data/fixtures/set19-live-roll/config.json \
  --planning-clip --assume-bench-space --stride 15 > hud-replay.jsonl
```

`--planning-clip` xác nhận đoạn đã chọn đang ở góc nhìn của chính người chơi trong pha chuẩn bị. `--assume-bench-space` cho phép thử gợi ý khi người chạy đã kiểm tra bench còn chỗ. Nếu thiếu cờ này, đường thử bỏ qua roll. Mục tiêu và các tham số pool đến từ config. File nhãn sự kiện dùng riêng để đối chiếu sau khi chạy.

Bộ đọc lấy mẫu từng N frame gốc và kiểm tra PTS FFmpeg theo dữ liệu FFprobe. Ở nguồn 60 fps, `--stride 15` tương đương 4 Hz. Kết quả gồm bản ghi `hud`, gợi ý hoặc lý do bỏ qua, và mốc thu hồi. `mediaTimeMs` trên gợi ý là thời điểm ảnh xuất hiện. `emittedAtMediaMs` ghi thời điểm chương trình thực sự phát kết quả theo đồng hồ replay. Gợi ý hết hạn sau 250 ms mặc định tính từ frame và có thể bị thu hồi sớm hơn khi HUD đọc được một thay đổi.

Danh mục patch 19.1 gồm 94 mục. Tên trùng như hai biến thể Akali cần thêm bằng chứng ngoài tên. Bậc tướng lấy từ danh mục và giá mua lấy từ ảnh. Chữ số 0 trên nút roll được giữ nguyên. Ô shop thiếu bằng chứng giữ `null`. Adapter hỗ trợ `empty` khi nguồn xác nhận ô trống, còn bộ OCR thử nghiệm hiện chưa nhận diện trạng thái này. [Danh mục Riot Data Dragon](https://ddragon.leagueoflegends.com/cdn/16.23.1/data/en_US/tft-champion.json)

Ca chạy 1× ở trên dùng profile Un33d và chỉ phát gợi ý roll. Bench, góc nhìn và pha chưa được nhận diện tự động. Đã có [kiểm định độc lập trên VOD Scarra](set19-independent-hud-validation.md). Chưa có phép đo trên cửa sổ game.

### Bật bộ dò shop Rust

Replay mặc định dùng OCR Python. Để thêm bộ dò đổi shop giữa hai lượt OCR, build bản release rồi thêm `--rust-shop-guard` vào lệnh replay.

```bash
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
node scripts/replay-set19-hud.js --video /path/to/rollout182.mp4 \
  --profile scripts/hud-campaign/un33d-2946880569-1080p.json \
  --config src/data/fixtures/set19-live-roll/config.json \
  --planning-clip --assume-bench-space --stride 6 --rust-shop-guard
```

Đường Rust phát thêm `shopChange`, `shopCovered`, `shopVisible` và `staleOcrDropped`. Khi bảng bán quân che shop, replay thu hồi gợi ý và chờ mẫu OCR chụp sau lúc shop hiện lại. Nếu nội dung shop giữ nguyên thì phiên bản shop cũng giữ nguyên. Xem [handoff và số đo](handoffs/set19-shop-change-guard.md).

Sau khi tích hợp, hai lượt Un33d ở 10 Hz dùng cùng clip và profile. Đường mặc định chạy trước khi build binary Rust, xử lý 100 mẫu và phát kết quả OCR của frame 306 khoảng 18 ms sau cú roll. Đường bật Rust thu hồi gợi ý ở frame 309, 17 ms sau cú roll, và loại kết quả frame 306. Khi riêng ô Briar trống, một gợi ý từ frame 186 vẫn phát muộn 4 ms, trước khi bộ dò xác nhận thay đổi.

### Kết quả trên clip roll 10 giây

Đối chiếu `emittedAtMediaMs` với giao dịch ở 5.133 ms theo PTS. Gợi ý đến muộn là gợi ý tính từ frame trước giao dịch nhưng phát sau mốc này. Độ trễ thu hồi tính từ giao dịch đến lúc gợi ý của shop cũ thực sự bị xóa. Các lượt chạy dưới đây dùng đường OCR mặc định và tuổi gợi ý 250 ms.

| Nhịp lấy mẫu | Số mẫu / bỏ | P95 khung đến kết quả | Gợi ý gần nhất trước giao dịch | Gợi ý shop cũ đến muộn | Xóa gợi ý shop cũ |
|---|---:|---:|---:|---:|---:|
| 4 Hz | 40 / 0 | 63,5 ms | 86,5 ms trước | 0 | 117,5 ms sau |
| 7,5 Hz | 75 / 0 | 58,4 ms | 19,6 ms trước | 0 | 121,4 ms sau |
| 10 Hz | 100 / 0 | 64,7 ms | 86,3 ms trước | 1 | 121,7 ms sau |
| 15 Hz | 150 / 0 | 61,2 ms | 21,8 ms trước | 0 | 44,2 ms sau |

Các giá trị lấy từ một lượt mỗi nhịp trên Cloud. Lượt 15 Hz độc lập mất khoảng 252 ms khởi động trước đồng hồ replay. Lượt 15 Hz khác có p95 121,0 ms trong lúc chạy kiểm thử. Ở hai snapshot có nhãn, frame 300 và 308, lượt 15 Hz đọc đúng cả vàng, HP, cấp, XP, stage, round, giá roll và đủ ID, bậc, giá ở 10/10 ô shop. Kiểm tra ảnh riêng ở trận thứ hai đọc đúng nút roll 0 vàng. Các ROI HP của trận thứ hai vẫn cần hiệu chỉnh.

Ở 10 Hz, frame 306 xuất hiện trước giao dịch khoảng 33 ms. Kết quả frame đó đến muộn 15,7 ms, trong giới hạn tuổi hiện tại. Để xóa cảnh báo kịp hơn, cần kiểm tra shop đổi trực tiếp từ hình ảnh giữa các lượt OCR và bỏ kết quả đang chờ của shop cũ.

## Phát gợi ý theo dữ kiện HUD

Đường OCR replay và capture màn hình phát `suggestion` cho trạng thái mới có hành động hợp lệ. `stateRevision` tăng khi có giá trị đã đọc thay đổi hoặc có trường mới được xác nhận. Các trường hiện có gồm vòng đấu, vàng, HP, cấp, XP, giá roll, ô bench trống, từng ô shop và phiên bản shop do detector xác nhận.

Cùng một trạng thái chỉ phát một gợi ý. Ảnh mới cùng dữ kiện có thể phát `suggestionRefresh` để gia hạn thẻ đang hiện, với `suggestionFrame` trỏ về lần phát ban đầu. Giao diện dùng refresh để cập nhật thời hạn, không tạo thẻ mới. Giá trị bị che hoặc không đọc được vẫn có thể làm guard thu hồi thẻ. Việc đọc lại giá trị cũ sau đó không tự phát lại gợi ý. Khi trạng thái thực sự đổi, engine có thể phát lại cùng lời khuyên ở một `stateRevision` mới.

Vị trí tướng trên bàn đối thủ chưa được OCR HUD xuất ra. Pipeline ảnh hiện cần bộ đọc vị trí trước khi thay đổi đó có thể kích hoạt đánh giá lại.
