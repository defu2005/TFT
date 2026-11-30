# Handoff data-first foundation

Ngày 2026-11-30. Base master 013450a. Nhánh codex/data-first-foundation.

Đã làm: kiến trúc và lộ trình mới (đề xuất), contract V1, validator + quality audit, offline audit CLI, opt-in observation replay qua nguồn replay cũ, test. Không thay cơ chế thu RAM, HUD, simulator, engine scoring, log schema, live mode, claims hoặc dependency. Không merge.

Kiểm chứng trong phiên: 15 kiểm tra JavaScript trực tiếp với cùng thân hàm sẽ ghi vào source; không chạy Node suite trong máy repo, chưa chạy test file bằng Node và chưa có dữ liệu thật theo contract. Chạy `node --test src/ingest/observations.test.js` và `npm test` trước review. CLI `node scripts/audit-observations.js <jsonl>`.
Bước tiếp: G0 regression; một producer nguồn đã được phép, 3–5 phiên G1 có nhãn độc lập; sau đó timeline/fusion. Đừng đánh dấu G1 đạt từ fixture. Không tự đổi chủ hoặc merge.

## Pilot HUD offline ngày 30/11/2026

Nhánh `codex/data-first-vod-pilot` tách từ `master` ở `013450a` và cherry-pick nền observation `c0da89e`. Mã pilot ở `39fb629`. Đã kiểm tra 25 đầu nhánh và sáu PR. PR #1–#5 đã vào master. PR #6 vào nhánh Fable. OCR production `fadd218` đã vào master, 23 OCR log `1b4c468` và nhãn thử nghiệm Nifty `ba387bf` vẫn ở nhánh dữ liệu. RAM `0286a5b` có device/package/process inventory, dashboard, archive và kết quả fixture K40 trong audit, chưa có trường Game State. Các nhánh sim C/DT/E/R giữ lần lượt các kết quả CEM, clone, đánh giá và nguồn patch. Nhánh Fable `b89b2af` và các nhánh densify có bằng chứng VOD và schema fight-v1, cổng combat vẫn mở. Xem [ma trận độ phủ](../data-coverage.md).

### Cách phát lại một bundle

Đặt tệp trong `captures/` hoặc thư mục cục bộ của phiên. Giữ video/ảnh, log và nhãn gốc cùng manifest bên ngoài Git. Đặt thời hạn và quyền giữ bằng chứng trong sổ nguồn của người sở hữu. Với clip tự ghi và bố cục đã được kiểm tra, chạy:

```sh
python scripts/hud-reader.py --video captures/clip.mp4 --interval 0.25 > captures/ocr.jsonl
node scripts/replay-hud-evidence.js seal captures/source.json > captures/evidence.json
node scripts/replay-hud-evidence.js replay captures/evidence.json > captures/replay.json
node scripts/replay-hud-evidence.js replay captures/evidence.json --report-only
```

Ví dụ `captures/source.json` cho clip Set 18 tự ghi. Xác minh set trước khi dùng catalog Set 18. Nếu biết patch, lưu nguồn xác minh theo metadata. `mediaOriginMs` là mốc bắt đầu trên đồng hồ media đã khai báo. Có thể dùng 0 cho clip riêng lẻ. Với ảnh tĩnh, khai báo `captureMode: "images"`, giữ `source: "image"` trong từng dòng OCR và thêm `frame` cùng `mediaTimeMs` từ sổ nguồn ảnh.

```json
{
  "schema": "tft.hud-evidence.input.v1",
  "matchId": "pilot-match-01",
  "streamId": "screen-01",
  "label": "real",
  "set": "18",
  "patch": null,
  "captureMode": "video",
  "collectorVersion": "013450a",
  "mediaOriginMs": 0,
  "provenance": {
    "reference": "Recording supplied by its owner for this pilot",
    "rights": "Approved for local post-game analysis"
  },
  "artifacts": { "ocr": "ocr.jsonl", "media": "clip.mp4", "labels": "labels.json" }
}
```

`media` và `labels` là tùy chọn. Các tệp riêng tối đa 64 MiB, kể cả OCR sau giải nén. Manifest đóng dấu byte và SHA-256. Khi phát lại, CLI xác minh từng artifact, từ chối sai checksum và lưu tham chiếu từ mỗi quan sát đến bản ghi OCR. Video được lưu như bằng chứng để có thể chạy lại OCR. Agent chạy video và đối chiếu timestamp chủ động, manifest tự kiểm tra toàn vẹn nội dung. Các trường HP, stage, round và XP vắng mặt trên collector hiện hành. Null ở shop là chưa biết. Thẻ đặc biệt được giữ đúng vị trí. Giá đọc từ ảnh và tier tra catalog có provenance khác nhau. Pilot giữ tier ở null vì V1 chưa biểu diễn được provenance cấp thuộc tính trong shop.

Nhãn `tft.hud-labels.v1` trùng `matchId`, `streamId`; `method` mô tả quy trình gắn nhãn trước khi xem kết quả OCR. Chỉ điền vào `values` khi xác nhận được nhãn. Dùng `hidden` cho trường bị che. Mốc thiếu OCR vẫn nằm trong mẫu số cho giá trị nhìn thấy.

```json
{
  "schema": "tft.hud-labels.v1",
  "matchId": "pilot-match-01",
  "streamId": "screen-01",
  "method": "Manual transcription before opening OCR output",
  "frames": [
    {
      "timeMs": 250,
      "values": { "gold": 17, "shop.1": "champion:DA_18_Rakan", "price.1": 1 },
      "hidden": ["level"]
    }
  ]
}
```

`shop.1` tới `shop.5` nhận `champion:<id>`, `offer:<id>` hoặc `empty`; `price.1` tới `price.5` chấm riêng. Kết quả giữ thứ tự đúng theo stream gốc, trạng thái thiếu và gap sequence. Độ phủ tính trên nhãn nhìn thấy, độ đúng trên giá trị đã phát ở cơ hội nhìn thấy. Báo cả giá trị sai và giá trị phát ở vùng bị che. Khi chưa có nhãn, chỉ báo số trường được nhận dạng trên toàn stream. Mục tiêu 99%/95% và 250 ms là mục tiêu pilot đề xuất trong brief.

### Kết quả có thể tái lập

| Phép thử | Nguồn và kích thước | Kết quả |
| --- | --- | --- |
| Phát lại toàn bộ OCR archive | 23 gzip tại `1b4c468:data/hud-logs/set18/`, 174.492 mẫu, 10.942.454 byte | 102.933 vàng, 59.917 cấp, 98.002 khung có ít nhất một ô shop. 381.000/872.460 slot có ID/kind, 379.812 có giá; 28.956 gap nội bộ. Cả 23 số dòng khác sổ campaign, không suy ra phiên bản collector hoặc patch từ sổ. |
| Đối chiếu archive đơn | Trận 23, log key `2927052824-13230000`, 10.631 mẫu, 159 gap | Một nhãn tay cũ khớp vàng 17 tại media 630.000 ms. Không có ảnh gốc trong bundle. OCR đầu-cuối p50/p95/p99 74,69/302,98/530,67 ms. Lượt replay lại cùng evidence cho chuỗi 10.631 observation giống nhau. Hai lượt local gồm nén/đọc/kiểm/chuyển/JSON có wall 295–513 ms và đỉnh RSS khoảng 187 MiB. |
| Nhãn mù trên ảnh đã có | Bốn ảnh 852×480 tại `b89b2af:tft-sim/data/vod_out/20261125/P1/twitch-2895200738/frames/`, mốc 1300000/1400000/1600000/1700000 ms, SHA nhãn gốc `8410cbbe2a7cad58eb1e059f998a324127581cff9c4ed63879f77f26356a9e8a` | Profile mặc định bỏ trống cả bốn khung. Profile có sẵn `dishsoap-2906219397-720p.json` khớp dịch HUD khoảng 47 px, phục hồi vàng 3/3 và cấp 3/3. Đọc đúng 8/15 vị trí shop có nhãn, trong đó 6 slot trống giữ unknown. Phát 8/9 giá nhìn thấy, 7 đúng và 1 sai. Khung bị che không phát giá trị. OCR p95 152,47 ms trên 4 lượt ảnh tĩnh. |
| Gate quyết định | Tất cả input HUD trên | Abstain do thiếu HP và stage và chưa xác minh patch. Không chạy engine trên trạng thái được điền bằng giả định. Benchmark engine riêng 200.000 lượt, khoảng 84 ns/lượt trên cloud, chỉ đo tốc độ tính toán. |

Bốn ảnh có nhãn dùng để chẩn đoán cục bộ từ evidence đã nằm trong lịch sử repo. Quyền sử dụng VOD gốc chưa xác minh; không dùng tập này để nghiệm thu nguồn, phát hành hay huấn luyện. Có 54 nhãn tay lịch sử trong `docs/hud-validation/set18-replays.json` nhưng không trùng 23 OCR archive. Không tải lại VOD Twitch khi chưa có quyền.

Node master 182/182, nhánh pilot 197/197. OCR Python 19/19 với asset ZIP ghim theo `docs/hud-reader.md`. Sim 8 đạt, một skip do checkpoint không sẵn. G0 đạt cho lát cắt HUD offline. G1 chưa đạt điều kiện nhiều phiên có video hợp lệ, patch và nhãn giữ riêng. G2 mới tái hiện chuỗi partial state của một stream. G3–G5 chưa đạt.

Tiếp theo dùng bản quay K40 do người dùng cung cấp, xác minh phiên bản và bố cục, đóng dấu evidence, ghi nhãn trước khi mở kết quả OCR rồi đo. Xác nhận set trước khi dùng HUD reader Set 18. Ưu tiên bổ sung HP, stage/round và XP sau khi có nhãn đủ quan sát, sau đó xử lý phân giải shop và price. Pilot USB fixture và số liệu combat lịch sử phục vụ những gate khác.
