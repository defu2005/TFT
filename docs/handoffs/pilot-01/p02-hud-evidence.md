# Pilot-01 · P02 · Bằng chứng HUD cho replay nghiệm thu

Base `013450a6d57ad766401660e6999fa92f99cceb42` · Nhánh `codex/pilot-01-p02-hud-evidence-c2a509de` · Claim `cd57b310cee74a64ce54ad4b6c077b18985eceba`. Báo cáo này là đầu ra duy nhất của P02.

Có mốc lịch sử cho cả bốn nhóm yêu cầu. Nhãn tay và số liệu chấm trong Git đủ để chọn mốc shop có giá và HUD bị che. Archive trận 23 cung cấp dòng OCR thật cho giá, vàng và cấp bị bỏ trống. Nhãn tay cùng log sự kiện của BoxBox cho phép kiểm độc lập hai trường hợp thiếu vàng/cấp tại mốc nhãn. Replay nghiệm thu từ video gốc vẫn cần đối chiếu ảnh, log và đồng hồ theo từng nguồn.

## Mốc chọn từ báo cáo 720p

Các mốc dưới đây nằm ở base, tệp [`docs/hud-validation/set18-replays.json`](https://github.com/defu2005/TFT/blob/013450a6d57ad766401660e6999fa92f99cceb42/docs/hud-validation/set18-replays.json#L525), blob Git `120e542e83a55764d4a16893c8c7d09b6501cbbe`. Trong `current720pReplay.sources`, tìm clip và dòng `labeledFrames` theo `(frame, mediaTimeMs)`. Chỉ số ô trong báo cáo này tính từ 1. `frame` ở đây là chỉ số lấy mẫu 4 Hz và `vodTimeMs` đã được lưu riêng.

| Trường hợp | Nguồn và mốc | Nhãn tay | Kết quả OCR đã lưu và cách đối chiếu |
| --- | --- | --- | --- |
| Shop có đủ năm giá | Dishsoap [VOD 2906219397](https://www.twitch.tv/videos/2906219397), `woods`, frame 6, clip 1.500 ms, VOD 598.500 ms | Vàng 2, cấp 3. Từ trái sang phải Rakan 1, Gromp 2, Rakan 1, Pebbles 1, Rakan 1. | `clips.woods.score.details` ghi `errors: []`, `late: false`. So từng ID và `price` trong log `independent-dishsoap-2906219397-woods-verified.jsonl.gz` khi lấy được log. |
| HUD bị che | Cùng VOD và clip, frame 2, clip 500 ms, VOD 597.500 ms | `cohort: hiddenHud`, `hudVisible: false`, năm ô `hiddenSlot`, vàng và cấp không nhìn thấy. | `current720pReplay.summary` → nguồn tương ứng → `otherLabeledHud` giữ `hudDetected: false`, vàng/cấp `null` và năm ô `null`. Dùng cùng log trên để kiểm lại. |
| Shop đóng, vàng/cấp còn thấy | Dishsoap [VOD 2901713662](https://www.twitch.tv/videos/2901713662), `late`, frame 2, clip 500 ms, VOD 1.737.500 ms | `cohort: shopHidden`, vàng 48, cấp 6, năm ô `hiddenSlot`. | Nhánh `otherLabeledHud` của nguồn này ghi `hudDetected: true`, vàng 48, cấp 6 và năm ô `null`. Log cần lấy là `independent-dishsoap-2901713662-late.jsonl.gz`. |

SHA-256 tham chiếu nhãn được báo cáo cho hai nguồn lần lượt là `488aecfa54ad678ca45d3f2577263a8cb4119b8f9e18b77dd3bfc3ec16b48e89` và `21d47fe3088b5bcac4de45f6c693e00bd543e17f1e8e5849e3eaa3572fbea251`. Đây là hash tham chiếu do đợt trước lưu. Hai nguồn dùng `scripts/hud-campaign/dishsoap-2906219397-720p.json`. Hash lịch sử của `scripts/hud-reader.py` là `9c2831f43aed91aef78268da0d518625e49fd086035ff1dc015537ad965942f5`, còn file ở base có hash `8f9fa05e91cd70f554fcc5cc3162e98b533ba5c7dbf57fff67a5aff876d6a936`. Ba hash của `hud_ocr.py`, `hud_tesseract.py` và catalog HUD trùng với `pinnedSha256` trong báo cáo.

Đối chứng thêm cho thẻ đặc biệt ở `specialOffers.paced.cases` cùng tệp: Setsuko [VOD 2911167981](https://www.twitch.tv/videos/2911167981), seek 3.780 s, frame 8, tức mốc lấy mẫu 3.782.000 ms trên đồng hồ VOD của phép đo. `expected` và `runs.after.evaluation[].actual` ở frame này đều là Phantom Armor giá 2 tại ô 5, chấm đúng và đúng hạn. Kiểm `shopOptions["5"]` riêng với `shopSlots[4]`. SHA-256 tham chiếu `bfa2f54208b16f3c5b8e43cf07ca74d95cd5714f3534d8663d61d62d65c54d73`.

## Giá, vàng và cấp bỏ trống trong archive thật

Nguồn [robinsongz 2927052824](https://www.twitch.tv/videos/2927052824), khóa `2927052824-13230000`. Đã giải nén và kiểm tra 10.631 dòng của [`data/hud-logs/set18/2927052824-13230000.jsonl.gz` tại `1b4c468910124715961944b42f3ce4eaa1ffc345`](https://github.com/defu2005/TFT/blob/1b4c468910124715961944b42f3ce4eaa1ffc345/data/hud-logs/set18/2927052824-13230000.jsonl.gz), SHA-256 gzip `d7767250043f3a4ffd32401bbcf42fc05968a5cbb3f2e5f96e7f43ead0c3044c`. Dùng timestamp tương đối **trong archive**. [Sổ campaign ở base](https://github.com/defu2005/TFT/blob/013450a6d57ad766401660e6999fa92f99cceb42/docs/hud-validation/set18-campaign.json#L3008) ghi mốc yêu cầu 13.230 s, mốc media 13.228,5 s và 10.781 mẫu. Offset và bản reader thực tế của archive cần xác minh bằng manifest hoặc ảnh đồng bộ trước khi gán timestamp VOD tuyệt đối.

| Trường hợp | `mediaTimeMs` / frame / dòng sau giải nén | Output OCR đã kiểm | Cách đối chiếu ảnh và nhãn |
| --- | --- | --- | --- |
| Đọc được tên, giá chưa biết | 216.750 / 867 / 868 | HUD thấy, vàng 0, cấp 2. Ô 2 `DA_18_Rakan`, `cost: 1`, `price: null`. Hai ô khác có giá 1. Mẫu đúng hạn. | Ghép ảnh theo frame và timestamp. Ghi riêng tên và giá nếu thấy chữ số. Hiện chưa có nhãn tay cho dòng này. Giữ ID và `price: null` khi replay đúng archive, kể cả khi nhãn sau đó xác nhận giá. |
| Thiếu vàng, cấp còn đọc | 310.000 / 1240 / 1241 | HUD thấy, `gold: null`, cấp 4, ba ô có tên và giá. `deadlineMissed: true`. | Nhãn tay vàng, cấp và trạng thái HUD trên đúng ảnh. Đây là mẫu OCR trễ có bản ghi, cần đếm riêng với mẫu thực sự bị bỏ. |
| Thiếu cấp, vàng còn đọc | 531.000 / 2124 / 2104 | HUD thấy, vàng 16, `level: null`, năm ô có tên và giá. Mẫu đúng hạn. | Nhãn tay cấp hoặc đánh dấu vùng cấp bị che. Chưa có ảnh để phân biệt hai khả năng. |

[`HANDOFF.md` ở base](https://github.com/defu2005/TFT/blob/013450a6d57ad766401660e6999fa92f99cceb42/HANDOFF.md#L91) ghi hồi quy cũ bỏ giá Ashe ở 1.897 s, Brambleback ở 2.450 s và vàng 17 ở 630 s, rồi bản `b6365799fcaa9947` đọc lại được. Archive đã kiểm phát giá Ashe 5 ở ô 2 (dòng 7455), giá Brambleback 4 ở ô 1 và 5 (dòng 9642), vàng 17 (dòng 2465). Muốn tái hiện các lỗi cũ phải lấy log của bản cũ và cặp ảnh/nhãn tương ứng. Giá archive ở 1.897 s và 2.450 s chỉ là output OCR đã kiểm trực tiếp. Báo cáo pilot VOD đã đối chiếu vàng 17 ở 630 s với một nhãn tay cũ, trong bundle thiếu ảnh gốc. [Handoff pilot VOD, `4478603687db23326815b6587286a9a4aa721302`](https://github.com/defu2005/TFT/blob/4478603687db23326815b6587286a9a4aa721302/docs/handoffs/codex-data-first.md)

## Đối chứng thiếu vàng/cấp với nhãn tay BoxBox

Nguồn [VOD 2924500482](https://www.twitch.tv/videos/2924500482), clip file02 bắt đầu ở giây 3.180 theo [sổ nguồn `ba387bf910a7f3a8104d3cc654d7d2c56d21fa3a`](https://github.com/defu2005/TFT/blob/ba387bf910a7f3a8104d3cc654d7d2c56d21fa3a/docs/agents/sources/2924500482-3180.md). Dùng `t_file_s`. VOD giây bằng 3.180 cộng thời gian file theo sổ, chưa xác minh PTS với MP4. Log [`data/hud-audit/collect/file02_collect_v2.jsonl`](https://github.com/defu2005/TFT/blob/ba387bf910a7f3a8104d3cc654d7d2c56d21fa3a/data/hud-audit/collect/file02_collect_v2.jsonl) có 1.449 event, reader khai báo `f54939a`, SHA-256 `4fa30fe5f29ef15f4ecea105d54d5e45b2732cc53bb37edd08e0643a8a36137d`. Đối chiếu sự kiện cuối cùng của từng trường tại hoặc trước mốc nhãn, dùng đối chứng cửa sổ 5 giây. Sự kiện rút lại giá trị có hiệu lực cho đến khi trường được phát lại, kể cả khi còn giá trị cũ.

| Mốc file / VOD theo sổ | Nhãn tay tại `ba387bf9:data/hud-audit/` | Event OCR tương ứng |
| --- | --- | --- |
| 362,8 s / 3.542,8 s | `heldout2_labels_file02.jsonl` dòng 15, HUD thấy, vàng 1, cấp 3. | Chưa có event vàng trước mốc. Cấp 3 từ giây 362,0, dòng 14, tuổi 800 ms. |
| 801,0 s / 3.981,0 s | `heldout_labels_file02.jsonl` dòng 21, HUD thấy, vàng 17, cấp 5. | Vàng 17 từ 798,0 s, dòng 355, tuổi 3.000 ms. Cấp đã rút lại bằng `null` tại 716,0 s, dòng 282, chưa phát lại tới mốc nhãn. |

Ba tập nhãn của BoxBox đều thuộc cùng trận, mỗi tập 60 mốc. Chúng kiểm được vàng/cấp của collector sự kiện. Replay shop vẫn dùng các nguồn khác. [Audit freshness và cách chạy tại `697715b08848cf720284fa0c2bd8de3db3778260`](https://github.com/defu2005/TFT/blob/697715b08848cf720284fa0c2bd8de3db3778260/docs/handoffs/codex-hud-freshness-audit.md)

## Kiểm tra trực tiếp bốn ảnh lưu trong Git

Nguồn [Frodan VOD 2895200738](https://www.twitch.tv/videos/2895200738), ảnh 852×480 tại [`b89b2afe06023c273770bb6e81f71d90c55274b7:tft-sim/data/vod_out/20261125/P1/twitch-2895200738/frames/`](https://github.com/defu2005/TFT/tree/b89b2afe06023c273770bb6e81f71d90c55274b7/tft-sim/data/vod_out/20261125/P1/twitch-2895200738/frames). Tên ảnh có dạng `twitch-2895200738-g1080_<mốc-ms>.jpg`. Đọc ảnh trực tiếp rồi chạy OCR riêng. Các mốc lấy từ tên ảnh và báo cáo pilot, chưa đối chiếu với PTS video. Quyền sử dụng lại video gốc chưa được xác nhận trong handoff, nên bộ ảnh dùng để chẩn đoán nội bộ.

| Mốc ms / blob Git của ảnh | Quan sát trực tiếp | Output OCR base với profile Dishsoap 720p |
| --- | --- | --- |
| 1.300.000 / `bdf06e8b311f8a3da11bfdb04253fcb591f26a85` | Vàng 11, cấp 4, Master Yi giá 3 ở ô 4 và Caitlyn giá 2 ở ô 5. | Vàng 11, cấp 4, có Caitlyn giá 2. Ô 4 `null`. |
| 1.400.000 / `1e359f75d91d40eec97e5ac6773bf4fb950cee1d` | Vàng 16, cấp 5, Akali giá 1 ở ô 3. | Vàng 16, cấp 5, Akali ở ô 3 với `price: 3`. Giá OCR sai. |
| 1.600.000 / `0e39ff29047c7501176fdd99a37093b015533cd2` | Màn hình chọn augment che HUD vàng/cấp/shop. | `hudDetected: false`, vàng/cấp và năm ô đều `null`. |
| 1.700.000 / `69bcd509ccea635ca5e1917377d2bc33875a0ec9` | Vàng 47, cấp 6, ô 1 trống. Ô 2–5 là Leona 1, Gromp 2, Xayah 1, Diana 3. | Khớp vàng/cấp và bốn ô có thẻ. Ô 1 `null` trong OCR, ô trống xác nhận bằng ảnh. |

## Replay và kiểm chứng

- Base `scripts/hud-reader.py` phát `mediaTimeMs` theo lịch lấy mẫu và `deadlineMissed` riêng. Ghép log bằng timestamp và frame. `capturedAtMs` là đồng hồ lúc thu. Để kiểm đúng khung video, giữ offset cắt thực tế và PTS từ `ffprobe`. Tách ô trống xác nhận bằng ảnh, ô bị che, ô OCR chưa biết, tên có giá `null`, giá sai và mẫu không có dòng.
- `src/ingest/standaloneSource.js` nhận HUD live đã xác minh. Dùng đường `scripts/replay-hud-evidence.js` ở nhánh pilot để replay HUD offline với manifest, hash và nhãn riêng. So `shop.1`…`shop.5` và `price.1`…`price.5` riêng. `src/data/fixtures/handread-18-6.json` có `cost` và ô `null` nhưng thiếu VOD, timestamp, giá HUD và trạng thái nhìn thấy. `replay-synthetic.json` cùng các ca dựng trong `standaloneSource.test.js` dùng kiểm hành vi. `scripts/replay-real-match.js` tự dựng vàng, cấp từ đội hình và shop từ snapshot, nên không dùng các trường đó làm nhãn HUD. [Mã replay HUD tại `44786036`](https://github.com/defu2005/TFT/blob/4478603687db23326815b6587286a9a4aa721302/src/ingest/hudEvidence.js)
- `codex/data-first-hud-telemetry` `2f28c6831a2da765a17715e1ebeee6c101e14414` cung cấp nền evidence. Handoff `hud-realtime-progress` `fadd2183892c2d364ffb5e08dc0074785dd097d3` ghi nguồn và chạy hồi quy. Đối chiếu thêm `hud-realtime-handoff` `5954d5f3ea63fde03e1d81c4ae3b7f6c67bc2253`, `archived-hud-alignment` `37cdcc5f4cc36c465c7bc65d8e2cc2f30fd7dd44` và `hud-shop-knowledge` `9c7dfa4eaacafda26f9ef6ad756dc1c9143afafc`. Hai log cùng VOD chưa xác nhận được độ lệch từng khung. Khớp catalog chưa xác nhận được patch hoặc giá trên ảnh. [Handoff alignment](https://github.com/defu2005/TFT/blob/37cdcc5f4cc36c465c7bc65d8e2cc2f30fd7dd44/docs/handoffs/codex-archived-hud-alignment.md) · [Handoff shop knowledge](https://github.com/defu2005/TFT/blob/9c7dfa4eaacafda26f9ef6ad756dc1c9143afafc/docs/handoffs/codex-hud-shop-knowledge.md)
- `offline-decision-evidence` `c8ad01c389b2a30915b39fda29d932b233836aa0` còn cần patch đã xác minh, context và các trường ngoài HUD này để nghiệm thu quyết định. Pilot của `tft-vod-factory` `48f5d17cba847b6167e937cb7582b4fa0196eeea` kiểm mép clip và PTS, cung cấp quy trình chuẩn bị media. [Handoff quyết định](https://github.com/defu2005/TFT/blob/c8ad01c389b2a30915b39fda29d932b233836aa0/docs/handoffs/codex-offline-decision-evidence.md) · [Pilot VOD Factory](https://github.com/defu2005/TFT/blob/48f5d17cba847b6167e937cb7582b4fa0196eeea/vod-factory/PILOT.md)

Kiểm chứng trong phiên này trên Python 3.12.14, Tesseract 5.5.0, FFmpeg 7.1.5, Node 24.22.3.

```bash
TFT_SET18_ART_ZIP=/path/to/set18-assets.zip python3 -B scripts/test_hud_ocr.py -v
node --test src/ingest/standaloneSource.test.js
python3 -B scripts/hud-reader.py --image /path/to/frame.jpg \
  --profile scripts/hud-campaign/dishsoap-2906219397-720p.json
gzip -dc /path/to/2927052824-13230000.jsonl.gz | sed -n '868p;1241p;2104p;2465p;7455p;9642p'
python3 -B audit_collector_freshness.py file02_collect_v2.jsonl \
  heldout_labels_file02.jsonl heldout2_labels_file02.jsonl val3_labels_file02.jsonl
```

- HUD Python 19 đạt, 0 skip với [ZIP ghim](https://github.com/kokoforme1987-cmd/tft-set18-assets/tree/cd0655631cba5b59782d7670b62c25004e59f7dc) có SHA-256 `1cfd67ba6951d47a480a71e45b1ee39719ee0e5bd3e97cd39098fea3f2c5cbf2`, 6,86 giây wall. Trước khi lấy ZIP, 14 đạt và 5 skip do thiếu ZIP. Video dựng trong suite xử lý 16/16 mẫu. Node standalone 9 đạt, 0 skip, 0,16 giây wall.
- OCR bốn ảnh tĩnh ở base mất 0,97 giây wall cho bốn lần gọi CLI. Đã chạy audit freshness gốc ở `697715b0` với 1.449 event và 180 nhãn. Phiên này kiểm kê bản ghi 4 Hz và bốn ảnh riêng lẻ, không có lượt giải mã video nguồn hay đo độ phủ theo FPS gốc.

## Tài sản cần lấy để chạy nghiệm thu từ media

- **Dishsoap 720p và Setsuko.** Người giữ phiên HUD cung cấp clip hoặc PNG nguyên khung tại các mốc trên, hai tệp log `.jsonl.gz` đã nêu và bộ nhãn/reference đã đóng băng. Tìm trong `production-shared-layout-final/` và `offer-validation/` dưới thư mục `whole-match-prototype` nêu trong `HANDOFF.md`. Cần driver hoặc manifest có seek, profile và hash reader. Giữ bản quyền sử dụng và bằng chứng patch nếu dùng cho gate real.
- **Trận 23.** Người giữ phiên campaign/HUD cung cấp `frames.json` và các ảnh còn giữ dưới `/workspace/scratch/tft-hud-optimization/full-match23-audit/`, log/nhãn của bản hồi quy cũ, và clip được phép hoặc ảnh trích đúng mốc cho ba dòng archive đã chọn. Nếu 16 ảnh cũ không chứa ba mốc đó, cần trích đúng các mốc hoặc chọn mốc khác có đủ cặp ảnh–log. Gói `/workspace/scratch/tft-handoff/tft-campaign-checkpoint.tar.gz` có thể giúp tra sổ và log. Sổ báo MP4 trận 23 đã dọn. Cần xác nhận đồng hồ video thực tế rồi gắn nhãn vàng/cấp/tên/giá độc lập trước khi mở OCR.
- **BoxBox file02.** Người giữ bản cắt trong phiên Nifty có thể cung cấp `02-boxbox-2924500482-03180.mp4` hoặc PNG nguyên khung tại 362,8 s và 801,0 s cùng manifest offset. Các nhãn và log đã kiểm được từ Git. Cần media nếu phải kiểm lại khả năng nhìn thấy và bằng chứng patch 18.6 mà sổ đang khai báo.

Các đường dẫn scratch lịch sử trên không có trong phiên này. Các mốc hiện đủ để dựng danh sách kiểm thử và đối chiếu artifact khi nhận được media.
