# Tái lập một lệnh cho HUD Student (Live Set 19)

Tài liệu này mô tả cách người thứ hai kiểm chứng lại đúng checkpoint HUD Live trên một checkout sạch chỉ bằng một lệnh, không cần đưa file weights `.npz` hay ảnh màn hình riêng tư vào Git.

## 1. Mục tiêu cần tái lập

- **Checkpoint Live HUD:** `hud-student-aggregated.npz` (nằm ngoài repo, truyền qua `--checkpoint`)
- **SHA-256 bắt buộc:** `b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa`
- **Cấu trúc mảng:** `w: (14, 32)`, `v: (32, 26)` (`shared_offers=True`, Set 19)
- **Manifest bằng chứng đã commit:**
  - `manifests/evidence/m1-live-normal-checkpoint-pilot.json`
  - `manifests/evidence/m1-live-normal-recovery-pilot.json`
- **Điểm vào suy luận sản xuất:** `tft-sim/scripts/propose_hud_image.py::frame_proposal`
- **Manifest lát cắt công khai:** `tft-sim/docs/hud-student-repro-v1.json`

## 2. Lệnh chạy trên checkout sạch

Từ gốc repo (không cần đặt `PYTHONPATH`):

```bash
python tft-sim/scripts/repro_hud_student.py --checkpoint <duong-dan-toi/hud-student-aggregated.npz>
```

Mặc định lệnh sẽ:
1. Kiểm tra nghiêm ngặt SHA-256 của `--checkpoint` khớp `b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa` và đúng kích thước `w=(14, 32)`, `v=(32, 26)` (nếu lệch sẽ dừng ngay với lỗi, không chạy tiếp).
2. Ghi lại `gitHead`, `manifestCanonicalSha256` (không lệ thuộc LF/CRLF) và `inferenceCodeSha256s` của 3 tệp suy luận gốc (`propose_hud_image.py`, `hud_policy.py`, `inspection_layout.py`).
3. Chạy **tách biệt hai đường suy luận** trong kết quả JSON:
   - **`slices.image_hud` (`executionPath: "propose_hud_image.frame_proposal"`):** 12 ca tổng hợp tất định (`evidenceKind: "synthetic_fixture"`), dựng khung RGB `1920×1080` đi qua `robin_inspection_layout()` và `frame_proposal()` — bao gồm cả `planXpBatch=true` (`full_board_rich_econ_xp_batch`), `benchVacancyUsed=true` (`bench_vacancy_blocks_buy`), thiếu 1 giá shop, thiếu HP, hoán vị shop và các ca thiếu HUD.
   - **`slices.robin_vod` (`executionPath: "hud_policy.hud_input_only"`):** đường chạy chỉ từ đặc trưng đã đọc tay (`evidenceKind: "public_vod_hand_read"`) trên 7 mẫu planning công khai trong `manifests/evidence/m1-teacher-robin-rich.json` (không đi qua `robin_inspection_layout`).

### Ghi rõ cấu hình runner cho từng ca & phân loại 4 trạng thái đầu ra

Mỗi ca thuộc `image_hud` và `local_frames` đều ghi rõ:
- `planXpBatch` (`true`/`false`) và `xpClicks` (khi `frame_proposal` tính ra lô bấm XP),
- `benchVacancyUsed` (`true`/`false`), `benchReferenceSha256s` (chỉ hash, không đường dẫn máy) và `verifiedEmptyBenchSlots` (khi bật `BenchVacancy`).

Trường `outcomeKind` tách biệt rõ 4 trạng thái (không gộp `hold` chủ động với thiếu bằng chứng):
- `proposal_action`: sinh đề xuất hành động khác `hold` (`buy_1..5`, `roll`, `level`, `field_1..9`).
- `proposal_hold`: quyết định chờ chủ động (`proposal == "hold"`), ví dụ `active_hold_zero_gold` và `bench_vacancy_blocks_buy`.
- `abstain_missing`: trả khóa `missing` do thiếu bằng chứng HUD/kinh tế/shop (không bao giờ tính là `hold`).
- `abstain_ambiguous`: không có `missing` và không có `proposal` vì nhiều hành động ứng viên khác nhau khi quét HP/giá chưa đọc hoặc hành động chọn rơi vào ô chưa đọc giá.

## 3. Khóa và kiểm chéo chuỗi hành động đối chiếu

1. **Người có file weights thật trên máy tạo file đối chiếu đã làm sạch:**

```bash
python tft-sim/scripts/repro_hud_student.py \
  --checkpoint <duong-dan-toi/hud-student-aggregated.npz> \
  --write-reference tft-sim/docs/hud-student-repro-reference-v1.json
```

2. **Người thứ hai trên checkout sạch kiểm khớp SHA-256 + mã suy luận + toàn bộ chuỗi quyết định (gồm `xpClicks` và `verifiedEmptyBenchSlots`):**

```bash
python tft-sim/scripts/repro_hud_student.py \
  --checkpoint <duong-dan-toi/hud-student-aggregated.npz> \
  --reference tft-sim/docs/hud-student-repro-reference-v1.json
```

Lệnh trả mã thoát `0` khi khớp hoàn toàn và mã `2` (kèm danh sách lệch từng ca) nếu khác hash, thiếu lát cắt bắt buộc theo `--mode` / `--frames-manifest`, `slices`/`cases` rỗng, lệch số ca, lệch `outcomeCounts` hoặc khác bất kỳ quyết định nào. Báo cáo ghi rõ `requiredSlices`, `verifiedSlices` và `verifiedCaseCount`.

3. **Tùy chọn chạy thêm trên khung Live thật cục bộ ngoài Git (khớp cấu hình `scripts/window-student.py` Live Normal):**

```bash
python tft-sim/scripts/repro_hud_student.py \
  --checkpoint <duong-dan-toi/hud-student-aggregated.npz> \
  --frames-manifest <duong-dan-ngoai-git/local-frames.json> \
  --plan-xp-batch \
  --empty-bench-reference <duong-dan-ngoai-git/empty-bench-reference.png> \
  --empty-bench-reference <duong-dan-ngoai-git/empty-bench-forest.png>
```

Mỗi phần tử trong `local-frames.json` có dạng `{"id": "frame_001", "image": "relative/path.png", "hud": "relative/path.hud.json"}` (có thể ghi đè riêng `planXpBatch` hoặc `benchReferences` theo từng ca). Lệnh luôn kiểm SHA-256 giữa ảnh và tệp HUD trước khi gọi `frame_proposal()`, và báo tách riêng `slices.local_frames` khỏi `slices.image_hud`.

## 4. Tách riêng các bản ghi mô phỏng lịch sử bị thiếu weights

Các dòng lịch sử dưới đây **không thuộc phạm vi tái lập của checkpoint Live HUD** và hiện không thể chạy lại chỉ từ repo này:

| Bản ghi đã track | Weights thiếu / cục bộ | Ghi chú |
|---|---|---|
| `tft-sim/results/fixed/real/play_v4_clone_v4.json` | `clone_v4_seed0.pt` (sinh bởi `tft-sim/scripts/bc_v4.py`) | Set 17; file kết quả JSON là bản ghi duy nhất còn lại cho đến khi tìm được đúng weights. |
| `tft-sim/results/fixed/real/play_v4_clone_scr.json` | `clone_v4_seed0.pt` (sinh bởi `tft-sim/scripts/bc_v4.py`) | Set 17; cùng weights bị thiếu như trên. |
| Các dòng M4 clone-43 (seed `420000–420099`) | `clone43_ep40_seed0.pt` (`3dc6141c…`) + shards `w6` | Set 17, chỉ có cục bộ; khác hệ thống với Live Set 19 HUD student. |
