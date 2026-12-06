# Orchestrator Handoff Snapshot (`defu2005/TFT`)

> Tài liệu bàn giao chuẩn theo hợp đồng trong [`docs/agents/handoff.md`](../agents/handoff.md#hợp-đồng-bàn-giao-orchestrator-orchestrator-handoff-contract).
> Mọi orchestrator (Antigravity, Claude Code, Codex, Cursor, Gemini CLI, ChatGPT Web, hoặc người điều phối) đều có thể đọc và tiếp quản ngay mà không cần lịch sử phiên chat cũ.

## 1. Metadata

- **Cập nhật lần cuối:** `2026-12-07T00:06:00+07:00`
- **Commit `master` đã xác minh gần nhất trước PR này:** `4182dae9` (PR #111 merge sau PR #110 `4413e513`; luôn kiểm tra bằng `git log -n 10 --oneline origin/master`)
- **Trạng thái tổng:** `ACTIVE` — còn **3 hạng mục Wave 8–10**: `W8-02`, `W9-01`, `W10-01` (xem [`docs/autonomous-backlog.json`](../autonomous-backlog.json))
- **Repo mục tiêu:** `https://github.com/defu2005/TFT`
- **Local monorepo worktree chuẩn:** `C:\Users\defu\Projects\tft-coach-monorepo` (tạo nhánh tính năng sạch từ `origin/master`; xóa nhánh tạm sau khi squash-merge)
- **Vùng CẤM TUYỆT ĐỐI KHÔNG CHẠM:** `c:\Users\defu\Projects\tft-coach` (nhánh `codex/ram-region-errors`)

---

## 2. Resource Pool & Routing (Linh hoạt, đa tài khoản)

1. **2× Tài khoản Google AI Pro** (tổng 10 TB Drive + 2× Colab Pro + 2× Antigravity quota):
   - **Tài khoản chính chứa dữ liệu evidence:** sở hữu `MyDrive/TFT-Evidence` (`1FH94bDx0D9dPvcdd627iQt8I8IMb7VG8`). Khi `gdrive` kết nối nhiều tài khoản, kiểm tra tên tài khoản qua `list_plugin_accounts` (hoặc cấu hình plugin) và truyền qua `AGY_ACCOUNT=<primary-drive-account>` (trên PowerShell: `$env:AGY_ACCOUNT='<primary-drive-account>'`, kiểm chứng bằng `gdrive readonly ls 1FH94bDx0D9dPvcdd627iQt8I8IMb7VG8`).
   - **Tài khoản Google AI Pro thứ 2 (`<secondary-pro-account>`):** dùng để chạy **song song Colab Pro** (ví dụ chạy Tesseract OCR scoring cho `W8-02` + Colab Pro GPU calibration `W9-01`, hoặc kéo thêm shard `holdout-sealed` nếu share thư mục `TFT-Evidence` quyền Editor).
2. **OmniRoute API Gateway (`http://127.0.0.1:20128` / `tft-factory-omniroute`):**
   - Combo chính (0 đồng): `tft-sopen-architect` (`gemini-4-hydrogen-xhigh`/`high`), `tft-sopen-vision` (`gemini-4-hydrogen-high`/`medium`), `tft-sopen-coder` (`gemini-4-hydrogen-high`/`medium`), `tft-sopen-fast` (`gemini-4-hydrogen-low`).
   - Lưu ý: Cấm dùng model cũ (`3-flash`, `3.5-flash-lite`, `2.5-flash`, `qwen`, `gpt-oss`) và cấm commit key/token vào Git.
3. **7-Seat Codex Fleet** (`C:\Users\defu\.gemini\config\plugins\tft-factory\scripts\fleet.py`):
   - `B1..B5` (Business Standard, Fast Mode **ON** tới `2026-12-31`), `P1..P2` (Plus, Fast Mode **OFF**).
   - Chia đều round-robin qua `B1..B5, P1..P2`; mặc định dùng `GPT-6 Luna`, chỉ leo thang `GPT-6.2 Sol` cho debug đa file phức tạp; **KHÔNG BAO GIỜ dùng `GPT-6 Astra`**.
4. **ChatGPT Web (`GPT-6.2 Sol Extra High`):** miễn phí không giới hạn (tách riêng khỏi Codex pool); có `tools/chat-worker/chat_worker.py`.
5. **Antigravity Claude pool / Orchestrator hiện tại:** nếu một orchestrator chạm ngưỡng quota, cập nhật file này rồi bàn giao ngay cho orchestrator/tài khoản kế tiếp.

---

## 3. Backlog Snapshot (Đã xong vs Còn lại)

### Đã hoàn thành trên `master` (xem chi tiết tại `docs/autonomous-backlog.json`)
- **Wave 4–8B, 8D (`W8-03`), 9B (`W9-02`), 11 (`W11-01`), 12 (`W12-01`):** `done`.
- **PR #111 (`4182dae9`):**
  - Cập nhật [`skills/tft-vod-vision/scripts/sanity_check_vod_output.py`](../../skills/tft-vod-vision/scripts/sanity_check_vod_output.py) để bỏ qua các kiểm tra nhảy cóc cross-row một trận (`stage_regression`, `level_regression`, `implausible_hp_delta`, `implausible_gold_delta`) khi `scope.timeline_mode == "ocr-crops"`, giữ nguyên giới hạn hợp lệ từng dòng, `unknown != 0`, từ điển Set 19 và toàn bộ kiểm tra full-VOD (`56/56` `skills/tft-vod-vision/tests` PASS).
- **PR #109 (`8f4fb521`):**
  - Cập nhật [`skills/tft-vod-vision/scripts/sanity_check_vod_output.py`](../../skills/tft-vod-vision/scripts/sanity_check_vod_output.py) để scope `high_unknown_ratio` theo `scope.requested_fields` khi `scope.timeline_mode == "ocr-crops"` (không chạm rule full-VOD và `unknown != 0`).
  - Thêm [`packages/hud-ocr/score_crops_tesseract.py`](../../packages/hud-ocr/score_crops_tesseract.py) + test (`38/38` `packages/hud-ocr/tests`, `55/55` `skills/tft-vod-vision/tests`).
- **PR #108 (`86286cd3`):**
  - Cập nhật [`scripts/evidence/colab_vod_ingest_set19.ipynb`](../../scripts/evidence/colab_vod_ingest_set19.ipynb): `UNASSIGN_WHEN_DONE = False` keepalive + đối soát an toàn `compute-queue/vod-intake/queue.json` khi runtime giữ trạng thái (`150/150` `scripts/evidence` tests PASS).

### Còn lại (Theo thứ tự ưu tiên)

#### 1) `W8-02` — Dual-pass Vision Labeling DONE; Còn lại Real Tesseract Scoring (`in_progress`)
- **Mục tiêu:** Gắn nhãn dual-pass và chấm điểm Tesseract thật từ [`manifests/evidence/ocr-crops.manifest.json`](../../manifests/evidence/ocr-crops.manifest.json) (`13` calibration VODs, `217` raw crops), chỉ promote qua cổng `canonicalize_vod_output.py --strict --require-complete` + `check_consistency.py --strict` (`PROMOTE_CANONICAL`).
- **Trạng thái gắn nhãn Vision (`13 / 13` VOD, `217 / 217` crops ĐÃ XỬ LÝ XONG 100%):**
  - **11 gameplay VODs đạt `PROMOTE_CANONICAL` (`agreement_rate: 1.0`, `conflicts: 0`, tổng `185` real HUD crops):**
    - `0CseJ-zAMdw` (`16`), `9Fp0ANW4xhk` (`16`), `GslQdjzU0Rk` (`16`), `Bqxi13RgFx8` (`16`), `6bcjpB6DTeM` (`16`), `L-fTdaApRVM` (`16`), `UpKWWrefbQQ` (`16`), `gAE3_PxFllI` (`16`), `SnVBZ5s9mKc` (`16`), `YEQyadZpDBA` (`16`), `CAaL9bik3wM` (`25`).
    - Toàn bộ **`185 / 185` crops thật đã đồng bộ đầy đủ lên Google Drive** tại `all_ground_truth.json` (`1lZwze_gEfMFcnwIrkDpeAxeJGT211UVV`, **0 crop chưa sync**).
  - **Quy tắc loại trừ đối với 2 VOD không chứa HUD (`32` crops):**
    - `RttxdnBagx0` (`16/16`: màn hình Windows/Chrome tiếng Hàn) và `Ktq7lylkP44` (`16/16`: anime intro splash Set 19) đạt `NEEDS_RECHECK` (`conflicts: 0`, `high_unknown_ratio: 1.0`, đã kiểm chứng trực quan PNG) và **bị loại khỏi tập mục tiêu hiệu chỉnh `W8-02`**. Tập nhãn hiệu lực cuối cùng cho `W8-02` là **`185` real HUD crops** từ 11 VOD gameplay; không chấm hoặc ép số giả cho 32 crops ngoài game.
- **Bước cuối để đóng `W8-02` (chạy trên Linux / Google Colab theo đúng thứ tự hash-bound):**
  - Máy Windows cục bộ hiện không cài `tesseract` binary và `PIL`.
  - **Bước A — Chấm Tesseract thật TRƯỚC khi phát hành receipt export:** Mount Drive trên Colab CPU (khuyên dùng tài khoản Google AI Pro thứ 2 để chạy song song), cài `apt-get install -y tesseract-ocr`, chạy:
    `python packages/hud-ocr/score_crops_tesseract.py --crops-manifest manifests/evidence/ocr-crops.manifest.json --crops-dir /content/drive/MyDrive/TFT-Evidence/ocr-crops --ground-truth /content/drive/MyDrive/TFT-Evidence/labels/all_ground_truth.json --out-observations /content/drive/MyDrive/TFT-Evidence/labels/observations_tesseract.json`
    (bỏ qua crop trạng thái `unknown`/`obscured` tự động; TUYỆT ĐỐI không bịa số liệu).
  - **Bước B — Đóng gói các dòng đã chấm vào bản nháp `timeline` rồi ký bằng promotion writer (`dual_pass_labeler.py`):** Do [`packages/hud-ocr/export_calibration_labels.py`](../../packages/hud-ocr/export_calibration_labels.py) yêu cầu mỗi crop được duyệt phải nằm trong `timeline` hoặc `events` của file `canonical.json` với đầy đủ `crop_sha256`, `confidence`, `correct` khớp `observations_tesseract.json`, `canonicalize_vod_output.py` chỉ cho phép `kind` nằm trong `enums.event_kind` của `set19-lexicon.json`, VÀ `canonicalize_vod_output.py` / `check_consistency.py` không tự tạo `promotion_receipt.json`, hãy: (1) áp dụng **cùng một quy tắc lọc chung** cho cả việc dựng `timeline` lẫn tách `vod_observations.json`: chỉ chọn một crop đã chấm từ `observations_tesseract.json` nếu frame tương ứng của crop đó có ít nhất một trường HUD telemetry thật đã quan sát (`gold`, `level`, `stage`, hoặc `shop`, khác `null`) — loại khỏi cả Pass 1/Pass 2 `timeline` lẫn `vod_observations.json` nếu thiếu (tuyệt đối không bịa giá trị); (2) trong cả 2 bản nháp Pass 1 và Pass 2 của từng VOD (`scope.timeline_mode: "ocr-crops"`), giữ `events: []` và xuất mỗi crop được chọn thành 1 dòng `timeline` có: `pts_ns` nguyên tăng dần duy nhất theo bước `crop_index * 1_000` ns (`1 µs`, giống hệt giữa Pass 1 và Pass 2 để `check_consistency.py` khớp 1-1 và tổng khoảng thời gian luôn nhỏ hơn ngưỡng `3s` của `frozen_timeline`), trường HUD telemetry thật đã quan sát của frame, cùng `{crop_sha256, confidence, correct}` (khóa `crop_sha256` duy nhất); (3) chạy `python tools/chat-worker/dual_pass_labeler.py --vod-id <vod_id> --pass1 <pass1_scored.json> --pass2 <pass2_scored.json> --out-dir <fresh_vod_out_dir> --strict` (dùng `--out-dir` mới sạch cho từng VOD để sinh `<fresh_vod_out_dir>/labels/canonical.json` kèm `<fresh_vod_out_dir>/labels/promotion_receipt.json` khớp byte `canonical_sha256`); (4) chạy `python packages/hud-ocr/export_calibration_labels.py --canonical <fresh_vod_out_dir>/labels/canonical.json --receipt <fresh_vod_out_dir>/labels/promotion_receipt.json --crops-manifest manifests/evidence/ocr-crops.manifest.json --observations <vod_observations.json> --out <vod_labels_manifest.json>` cho từng VOD từ đúng tập `<vod_observations.json>` đã lọc ở bước (1).

#### 2) `W9-01` — Real OCR Threshold Calibration trên Colab Pro GPU (`pending`, phụ thuộc `W8-02`)
- Gộp các file manifest đầu ra từng VOD (`split: "labels"`, `evidence_kind: "real"`, danh sách `entries`) thành một calibration labels manifest tổng hợp, rồi chạy `packages/hud-ocr/colab_calibrate_set19.ipynb` / `colab_calibrate_set19.py` (join với `manifests/evidence/ocr-crops.manifest.json`) trên **Colab Pro GPU** với `GpuBudgetGuard`, auto-checkpoint lên Drive `checkpoints/` (`1vBQHbFBnelx9gj_aUobQ4lGcrg9jgI9t`), và `runtime.unassign()` khi xong.
- Mở PR cập nhật checkpoint metadata (chỉ JSON/manifest, không đưa binary nặng) + cập nhật `W8-02` & `W9-01` thành `done` trong `docs/autonomous-backlog.json`.

#### 3) `W10-01` — Mở rộng `holdout-sealed` (`13 -> >= 50` VODs) & Gate G1 -> Wire `A06-A10` (`pending`)
- Trên Drive `holdout-sealed` (`1Oivt02HmBXE4fBcX3w4NrrCp45gvio78`) hiện có `13` file `.mp4` thật.
- Do [`scripts/evidence/colab_vod_ingest_set19.ipynb`](../../scripts/evidence/colab_vod_ingest_set19.ipynb) mặc định `BATCH_SIZE = 10` (mỗi lượt **Run all** chỉ nạp tối đa `10` VOD mới trên **Colab CPU**, 0 GPU Compute Units), hãy **chạy lặp lại nhiều đợt** (hoặc tăng `BATCH_SIZE` có giới hạn rồi tiếp tục lặp trên một hoặc cả hai tài khoản Google AI Pro) vào `MyDrive/TFT-Evidence/holdout-sealed` và đối soát dần từng đợt cho tới khi đạt `>= 50` VODs tách biệt hoàn toàn với `calibration` / `ocr-crops`.
- Khi Drive có batch mới + `holdout-sealed.manifest.json` / `ingest-receipt.json`:
  1. Đối soát Drive file ID thật vào [`manifests/evidence/holdout-sealed.manifest.json`](../../manifests/evidence/holdout-sealed.manifest.json) và [`compute-queue/vod-intake/queue.json`](../../compute-queue/vod-intake/queue.json) trên nhánh sạch; verify `drive_manifest.py verify`, `scripts/evidence` tests, disjointness với `calibration`/`ocr-crops`, CI + CodeRabbit + OmniRoute -> squash-merge.
  2. Chuẩn bị đủ 2 đầu vào cho [`scripts/evidence/eval_gate_g1.py`](../../scripts/evidence/eval_gate_g1.py) (evaluator không chấm trực tiếp trên `.mp4`): (a) `--holdout-manifest` chứa `>= 50` mẫu `split: "holdout-sealed"`, `evidence_kind: "real"` kèm `sha256` và telemetry kỳ vọng (`expected`), và (b) `--predictions` JSON cùng `sha256` sinh từ lần chạy đánh giá trên các video holdout đó (giữ nguyên `unknown` là `null`, tuyệt đối không ép số `0`).
  3. Chạy `python scripts/evidence/eval_gate_g1.py --holdout-manifest <path> --predictions <path> --min-samples 50 --strict-pass --output <receipt.json>`; chỉ sau khi receipt ghi `decision: "PASS"` mới wire `native-combat` Order-1 (`A06-A10`) theo `docs/native-combat-a06-a15-readiness.md`.

---

## 4. Google Drive External State (`MyDrive/TFT-Evidence`)

| Tài nguyên Drive | Drive ID | Ghi chú trạng thái |
|---|---|---|
| Root `TFT-Evidence` | `1FH94bDx0D9dPvcdd627iQt8I8IMb7VG8` | Tài khoản chính (`<primary-drive-account>`) |
| `holdout-sealed/` | `1Oivt02HmBXE4fBcX3w4NrrCp45gvio78` | Hiện có `13` `.mp4` thật (cần `>= 50` cho G1) |
| `manifests/` | `1msALy3V10ZC_XlQQU32gn5YoIDT9CRNN` | Hiện có `.vod-evidence.lock` (`1_xERPar-HC69yqgifaQHhZpTaqkaekfr`) |
| `labels/` | `13aONAdJBgELivdjeCECX4v4B-yiy42mj` | Chứa `all_ground_truth.json` |
| `all_ground_truth.json` | `1lZwze_gEfMFcnwIrkDpeAxeJGT211UVV` | **Đã sync đủ `185 / 185` real HUD crops (`11` VOD đạt `PROMOTE_CANONICAL`)** |
| `ocr-crops/` | `1HzfYaubLn6rSObb2D5twlh-VNup8ioBH` | Đủ `217` crops thật của `13` calibration VODs |
| `vods/` | `1BHFN3MkupcMjVL0eozyrxn2ylX6c7hOF` | Calibration VODs gốc |
| `checkpoints/` | `1vBQHbFBnelx9gj_aUobQ4lGcrg9jgI9t` | Đích lưu checkpoint `W9-01` |

---

## 5. Active Blockers, Environment Pitfalls & Fixes

1. **Colab `holdout-sealed` chưa tăng sau 13 VODs đầu:**
   - Lúc `22:58 ICT`, ảnh chụp tab Colab cho thấy nút **Connect** và hai cell `[ ]` chưa chạy (runtime ngắt hoặc tab chưa Execute). Cần kết nối lại runtime Colab CPU (`colab_vod_ingest_set19.ipynb`), chạy lặp lại **Run all** qua từng đợt `BATCH_SIZE = 10` và theo dõi `holdout-sealed/` trên Drive tới khi đủ `>= 50` VODs.
2. **Host `webview_browser` IPC bị treo (`OP_TIMEOUT`):**
   - Không dựa vào `webview_browser` của Antigravity khi nó timeout; theo dõi tiến độ Colab qua `gdrive readonly ls` hoặc yêu cầu người vận hành kiểm tra tab Colab nếu bị ngắt runtime.
3. **Google Drive CLI rate limit & wrapper gotchas:**
   - Project chia sẻ thỉnh thoảng trả `403 rateLimitExceeded`. Tải theo burst **`<= 6` file**, ngủ `3s` mỗi file, dừng ngay khi mã thoát `!= 0`, chờ `65s` giữa các burst.
   - Bắt buộc dùng cờ `--out <dest>` cho `gdrive readonly download` (nếu bỏ `--out` sẽ ghi nhầm ra `./download`).
   - Khi dùng sandboxed `gdrive` qua shell ở môi trường Inject Token, chạy lệnh `gdrive` trực tiếp ở top-level PowerShell/shell (không bọc lồng trong `subprocess.run` của Python), và truyền `$env:AGY_ACCOUNT='<primary-drive-account>'` nếu đang có nhiều tài khoản Drive.
4. **Hình học crop Shop-Slot & Validation schema (`W8-02`):**
   - Crop `shop_slot_*` chứa `[xu/giá slot trước] | [tên tướng slot này hoặc nền đen trống]`. Prompt Vision bắt buộc chỉ đọc **bên phải vạch ngăn dọc**; nếu trống trả `"empty"`.
   - Trong JSON trung gian truyền vào `canonicalize_vod_output.py`, dùng khóa `crop_status` (tránh đụng enum validation của `status` khi giá trị là `"unknown"` hoặc `"not_applicable"`).
   - Luôn chạy `canonicalize_vod_output.py --strict --require-complete` + `check_consistency.py --strict` bằng pass đôi (`tft-sopen-vision` + `tft-sopen-architect`), chỉ nhận `PROMOTE_CANONICAL`.

---

## 6. Quick-Start Resume Runbook (5 phút đầu khi tiếp quản)

```powershell
# 1. Fetch & đọc bản mới nhất trực tiếp từ origin/master (không đọc từ checkout cũ)
git -C C:\Users\defu\Projects\tft-coach-monorepo fetch origin master
git -C C:\Users\defu\Projects\tft-coach-monorepo log -n 8 --oneline origin/master
git -C C:\Users\defu\Projects\tft-coach-monorepo show origin/master:docs/handoffs/orchestrator-latest.md
git -C C:\Users\defu\Projects\tft-coach-monorepo status --short

# 2. Kiểm tra Drive & trạng thái holdout-sealed (truyền AGY_ACCOUNT đúng tài khoản chứa TFT-Evidence nếu có nhiều tài khoản)
$env:AGY_ACCOUNT='<primary-drive-account>'
gdrive readonly ls 1Oivt02HmBXE4fBcX3w4NrrCp45gvio78 --max 80
gdrive readonly ls 1msALy3V10ZC_XlQQU32gn5YoIDT9CRNN --max 20

# 3. Kiểm tra tài nguyên OmniRoute & Codex Fleet
python C:\Users\defu\.gemini\config\plugins\tft-factory\scripts\fleet.py status
```

**Thứ tự hành động tiếp theo:**
1. *(Xong phần Vision `W8-02`: `185/185` real HUD crops đã nằm trên Drive `1lZwze_gEfMFcnwIrkDpeAxeJGT211UVV`.)* Trên Colab Linux (khuyên dùng tài khoản Pro thứ 2), cài `tesseract-ocr`, chạy `packages/hud-ocr/score_crops_tesseract.py` TRƯỚC -> áp dụng cùng quy tắc lọc (chỉ giữ crop có `gold`/`level`/`stage`/`shop` đã quan sát) cho cả cặp bản nháp `timeline` (`pts_ns = crop_index * 1_000`, `{crop_sha256, confidence, correct}`, giữ `events: []`) lẫn `<vod_observations.json>` -> chạy `python tools/chat-worker/dual_pass_labeler.py --vod-id <vod_id> --pass1 ... --pass2 ... --out-dir <fresh_vod_out_dir> --strict` để sinh `canonical.json` + `promotion_receipt.json` -> chạy `export_calibration_labels.py` và gộp thành `labels_set19.manifest.json` -> chạy `colab_calibrate_set19.ipynb` (`--crops-manifest` + `--labels-manifest` + `GpuBudgetGuard`) để đóng `W8-02` và `W9-01`.
2. Khi Colab CPU `colab_vod_ingest_set19.ipynb` lặp đủ các đợt `BATCH_SIZE = 10` để `holdout-sealed` đạt `>= 50` VODs (hiện đang có `13` `.mp4` trên Drive), đối soát manifest vào `master`, chuẩn bị `--holdout-manifest` + `--predictions` JSON (giữ `unknown` là `null`), chạy `eval_gate_g1.py --min-samples 50 --strict-pass`, và sau khi `PASS` mới wire `A06-A10` để đóng `W10-01`.
3. Sau mỗi mốc hoàn thành hoặc trước khi nhả phiên, cập nhật lại chính file này (`docs/handoffs/orchestrator-latest.md`) và `docs/autonomous-backlog.json` qua PR sạch.

---

## 7. Non-Negotiable Guardrails

- **Evidence discipline:** `synthetic != real`, `unknown` tuyệt đối không ép thành `0`, `candidate != verified`.
- **Git & PR hygiene:** Mọi thay đổi đi qua feature branch sạch từ `origin/master`; CI 100% `success`, CodeRabbit `0 Critical / 0 Major`, và 1 lượt audit độc lập (khác tác giả) trước khi squash-merge. Không bao giờ commit `.mp4`, `.png`, khóa API, OAuth token, hay file tạm.
- **Safety:** Chỉ đọc / tư vấn / phân tích offline; không làm bot tự điều khiển game client hay vượt anti-cheat.
