# Replay Set 18 từ HUD đến quyết định

Nhánh `codex/set18-replay-integration` kế thừa cổng offline tại `c8ad01c389b2a30915b39fda29d932b233836aa0`, đi trước `master` `013450a6` 11 commit. Handoff này ghi phần tích hợp tiếp theo sau pilot-01.

## Chạy trên clip đã ghi

Chuẩn bị clip Set 18, profile HUD nếu cần, và ghi nguồn xác minh patch, quyền dùng clip, offset cắt và ánh xạ từ PTS khung nguồn sang đồng hồ lấy mẫu. Lệnh dưới dùng lưới nguyên 250 ms. Nếu profile mặc định lệch bố cục, thêm `--profile` trỏ đến profile đã kiểm tra.

```bash
python3 scripts/hud-reader.py --video /path/to/clip.mp4 --interval 0.25 > /path/to/ocr.jsonl
node scripts/replay-hud-evidence.js seal /path/to/source.json > /path/to/evidence.json
node scripts/replay-set18.js /path/to/evidence.json \
  --supplement /path/to/supplement.json \
  --knowledge /path/to/knowledge.json \
  --context /path/to/context.json \
  --require-labeled-decision > /path/to/replay-report.json
```

| File | Nội dung |
|---|---|
| `source.json` | Manifest `tft.hud-evidence.input.v1` theo [hướng dẫn hiện có](codex-data-first.md), với `captureMode: "video"`, `set: "18"`, và tên file cục bộ cho `ocr`, `media`, `labels` và `profile` nếu dùng. Điền patch số khi có nguồn xác minh. |
| `labels.json` | `tft.hud-labels.v1`. Nhãn chấm HUD phải được ghi độc lập trước khi xem OCR. Giữ các trường thấy được trong `values`, trường bị che trong `hidden`, và dùng đúng ID trong catalog. CLI chấm OCR bằng file này. |
| `supplement.json` | Object chứa `schema: "tft.hud-replay-supplement.v1"`, `hudManifestSha256` lấy bằng `sha256sum evidence.json`, và mảng `records` gồm các `tft.observation.delta.v1` có nguồn/evidence ID. Chỉ điền HP, cặp stage/round, XP và phase đã quan sát nhưng HUD chưa có dữ liệu. |
| `knowledge.json` | `tft.economy-knowledge.v1`. Bộ luật và roster phải khớp set, patch, label, có tham chiếu nguồn đối chiếu. Với replay thật, chỉ dùng `verified` sau khi kiểm odds, pool, số tướng mỗi bậc và các hằng số. |
| `context.json` | `tft.offline-decision-context.v1` với `patchEvidenceId` và evidence ID từng frame. Ghi board, bench, free rolls, target và dữ liệu từng ô shop. Nguồn đầu vào của chiến lược và số bản đối thủ giữ cần được ghi riêng. |

Các record bổ sung và context dùng cùng `matchId`, `label`, `set`, `patch`, `timeBasis` và timestamp của HUD. Với một clip, `timeBasis` là `media` và `timeMs = mediaOriginMs + mediaTimeMs`. Một record bổ sung chỉ có hiệu lực tại đúng mốc OCR, kể cả khi timeline giữ lại số đọc OCR trong cửa sổ tuổi. Khi phải căn nhiều luồng độc lập theo trận, dùng [CLI timeline và manifest căn chỉnh hiện có](codex-offline-decision-evidence.md).

Cổng quyết định lấy `cost` còn thiếu từ roster đã khớp set/patch/label. Báo cáo ghi `rosterTiers` với chỉ số ô từ 0 và giữ evidence ID từ HUD cho giá. Giá bị thiếu, ô chưa biết, tier mâu thuẫn và thẻ đặc biệt vẫn có thể chặn mốc đó. Để nghiệm thu đường mua đầu tiên, ưu tiên một mốc planning với năm thẻ tướng thấy rõ và một mốc thiếu dữ liệu để kiểm abstain.

Báo cáo JSON ghi hash đầu vào, điểm chấm HUD theo từng timestamp, lý do abstain theo mốc và quyết định khi đủ dữ liệu. Bỏ `--require-labeled-decision` để chẩn đoán bundle thiếu dữ liệu. Với cờ này, exit code 2 vẫn có báo cáo và cho biết chưa tìm được quyết định trên video thật ở mốc có nhãn HUD nhìn thấy, khớp với các trường được gắn nhãn. Exit code 1 là lỗi đầu vào hoặc chạy. `accuracy: null` trong kết quả decision cho biết chưa chấm hành động bằng nhãn độc lập.

## Kiểm chứng trên bằng chứng đã có

| Bằng chứng | Kết quả |
|---|---|
| **Archive robinsongz** `2927052824-13230000`, `1b4c468`, SHA-256 OCR `d7767250043f3a4ffd32401bbcf42fc05968a5cbb3f2e5f96e7f43ead0c3044c` | 10.631 mẫu OCR và 130 mốc hết hạn, tổng 10.761 snapshot. 10.761 abstain, 0 quyết định. Hai lượt chạy trên cùng manifest xuất JSON giống nhau từng byte. |
| **Ảnh Frodan** `2895200738`, tên khung `1700000` ms, blob `69bcd509ccea635ca5e1917377d2bc33875a0ec9`, nhãn tay trong [P02](https://github.com/defu2005/TFT/blob/8afeb768/docs/handoffs/pilot-01/p02-hud-evidence.md) | Một ảnh và một mốc nhãn khớp nhau theo mốc lịch sử. 10/11 trường được chấm đúng, gồm vàng, cấp và bốn cặp tướng/giá. Ô 1 được gắn nhãn trống và OCR giữ unknown. 0 quyết định do thiếu patch, trường bổ sung và context. Mốc chưa đối chiếu với PTS từ video nguồn. |

Để tái lập chẩn đoán archive, lấy gzip từ nhánh `1b4c468`, ghi manifest HUD với `captureMode: "video"`, `mediaOriginMs: 0`, `patch: null` và chỉ khai artifact OCR. Cửa sổ mặc định là 250 ms. Giữ video, ảnh, profile cục bộ, và log thô trong kho evidence.

## Kiểm thử

- `npm test` trên Node 24.22.3 đạt 211/211. Ca CLI kiểm tra mốc khớp, nhãn bất đồng, lệch timestamp 1 ms và manifest sai hash.
- `TFT_SET18_ART_ZIP=/path/to/set18-assets.zip python3 scripts/test_hud_ocr.py -v` đạt 20/20 với ZIP ghim SHA-256 `1cfd67ba6951d47a480a71e45b1ee39719ee0e5bd3e97cd39098fea3f2c5cbf2`. Video hồi quy của suite xử lý 16/16 mẫu ở 4 Hz.
- `PYTHONPATH=tft-sim/src python3 -m pytest -q tft-sim -rs` đạt 8, bỏ qua 1 do thiếu Torch. `npm run bench` hoàn tất 200.000 lượt trên input dựng sẵn.

## Mốc tiếp theo

- **Nguồn replay.** Cần một clip do người dùng hoặc người giữ bản quay cung cấp, có bằng chứng phiên bản và đủ thông tin ở một mốc planning. Handoff pilot xác định người giữ log/ảnh lịch sử. Các thư mục chia sẻ của Cloud hiện rỗng và các nhánh đã kiểm không có clip video. Vùng ghi đề xuất là hồ sơ evidence cục bộ và bổ sung kết quả vào handoff này.
- **Luật Set 18.** Đối chiếu odds, pool và roster với patch của clip. Hồ sơ `src/data/profiles/set18.candidate.json` là ứng viên với các nguồn còn thiếu. Giao riêng vùng dữ liệu nếu cần cập nhật profile. Nghiệm thu bằng tham chiếu từng bảng và bộ luật khớp định danh của replay.
- **Quyết định thật.** Hoàn thành sau hai đầu vào trên. Chạy lệnh với cờ nghiệm thu. Ghi action, timestamp, các evidence ID và hash bundle. Chỉ chấm chất lượng lời khuyên khi có nhãn hành động hoặc tiêu chí đánh giá độc lập.
