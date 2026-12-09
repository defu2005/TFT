# Bàn giao Dự án `defu2005/TFT` (Mốc Wave 27 — `6af13648`)

**Ca mới nhất ngày 10/12/2026.** Đọc [handoff của orchestrator](docs/handoffs/orchestrator-latest.md) để lấy trạng thái pause, kết quả TFT Live Normal, nhánh GitHub và các bước tiếp quản. [Đề xuất kiến trúc AI](docs/tft-ai-architecture-proposal.md) mô tả hướng vision tích hợp, trí nhớ và self-play tám ghế. Các mốc Wave 27 bên dưới giữ làm lịch sử.

- **Nhánh:** `master`
- **Commit gần nhất đã kiểm thử:** `6af13648` (`PR #184`, `PR #185`, `PR #186` đã merge)
- **Ngày:** `2026-12-08`
- **Trạng thái:** xong mốc Wave 27 (sẵn sàng chuyển giao Wave 28)

*(Lịch sử bàn giao Set 18 ngày 24/11/2026 được giữ nguyên trong lịch sử git theo `docs/agents/handoff.md`.)*

---

## 1. Mục tiêu tổng thể & Kết quả kiểm thử trên `master` (`6af13648`)

Xây dựng TFT Set 19 Coach hoàn chỉnh với đường dẫn thu dữ liệu VOD song song, thị giác cục bộ zero-Tesseract, bộ dự đoán thắng/thua combat có hiệu chuẩn trung thực, tìm kiếm chiến thuật hybrid, và đóng gói dataset YOLOv8 sạch (tách sẵn lớp AR Vision để scale sau này).

- **Regression suite trên `master` (`6af13648`): `498/498 PASS` (`0` fail, `0` skipped):**
  - `npm test`: `318/318 PASS`
  - `python -m unittest discover -s packages/local-vision/tests -p "test_*.py"`: `78/78 OK`
  - `python -m unittest discover -s tools/swarm-factory -p "test_*.py"`: `61/61 OK`
  - `PYTHONPATH=tft-sim\src python -m unittest tft-sim/tests/test_opponent_tracker.py tft-sim/tests/test_belief_search.py tft-sim/tests/test_combat_predictor.py tft-sim/tests/test_combat_dataset_builder.py tft-sim/tests/test_hybrid_coach_search.py tft-sim/tests/test_harness.py`: `41/41 OK`

---

## 2. Kiến trúc hệ thống & Bản đồ các gói chính

- **Pipeline dữ liệu & suy luận:**
  1. **Thu & Gắn nhãn VOD (`tools/swarm-factory/`):** `codex_vod_discovery.py`, `mine_combat_loss_segments.py`, `active_learning_labeler.py`, `web_gateway_client.py`, `multi_gateway_pool.py`, `board_unit_solver.py`.
  2. **Xuất dataset & đồng bộ danh mục (`tools/swarm-factory/`):** `export_yolo_board_dataset.py` → `prepare_yolo_colab_bundle.py` (chia train/val theo segment, `0` leakage + xuất `train_yolov8_board.py`), `cdragon_set19_sync.py`.
  3. **Thị giác cục bộ (`packages/local-vision/tft_local_vision/`):** `xp_reader.py`, `digit_reader.py`, `hud_anchor_detector.py`, `temporal_ar_tracker.py`, `ar_vision_session.py`, `pipeline.py`, `shop_price_reader.py`, `hp_stage_reader.py`, `viewport_rectifier.py`, `models/set19-digits-v1.json`, và script làm sạch `scripts/audit_and_clean_digit_templates.py`.
  4. **OCR theo profile (`packages/hud-ocr/`):** `hud_ocr.py`, `hud_tesseract.py`, `set19_postprocess.py`, `colab_calibrate_set19.py`, `profiles/set19-1080p.json`.
  5. **Mô phỏng & Dự đoán Combat (`tft-sim/src/tft_sim/`):** `combat_predictor.py` (`CombatOutcomeModel`), `combat_dataset_builder.py` (`build_combat_dataset`, `evaluate_combat_model_cv`), `hybrid_coach_search.py`, `opponent_tracker.py`, `belief_search.py`.
  6. **Coach Engine JS (`src/engine/`):** `arVisionBridge.js` → `advisoryOrchestrator.js`, `decide.js`, `odds.js`, `autoline.js`, `beliefState.js`, `traitOverlay.js`.
  7. **Hợp đồng & Nhân tốc độ cao:** `contracts/` (`combat-v1`, `lexicons/set10..20`, `rulesets/set10..20`, `tft-patch-registry.json`, `vod-input-v1`), `rust/` (`decision-core`, `economy-sim`, `mcp-transport`, `vision-core`), `native-combat/`.

---

## 3. Runbook Hạ tầng & Bẫy đã khắc phục (ĐỌC KỸ TRƯỚC KHI CHẠY)

### A. Codex Cloud `TFT Workspace` (5× Business `B1..B5` Fast ON + 2× Plus `P1..P2` Fast OFF)
- **`env_id` của `TFT Workspace`:** `f8e2cf0a-034b-41e5-8891-5e0e31109bf7~asenvcfg_7d0712599f208191b8811e62326ac090`
- **Cách gọi từ CLI:**
  - **KHÔNG** dùng `codex cloud exec` (trả lỗi `Error: no cloud environments are available for this workspace`).
  - **DÙNG:** `python tools/swarm-factory/cloud_dispatcher.py --transport conpty-cloud ...` (dùng native `codex.exe --cloud` qua Windows ConPTY). Với task cần clone/ghi file trong container cloud, truyền rõ `env_id` của `TFT Workspace` thay vì `"auto"`.
- **Kết quả kiểm tra thật trong `TFT Workspace` (`session_id = 6b17d328-b0d8-83ec-9059-edd0af41d0a5`):**
  - Public internet hoạt động (`curl -sI https://chatgpt.com` → `HTTP/1.1 200 OK`).
  - Có sẵn: `Node v24.22.3`, `Python 3.12.14`, `/usr/bin/chromium`, `/usr/bin/ffmpeg`.
  - **Chạy `gpt-web-gateway` bằng Secret `SESSION_JSON_GZ_B64` (Orchestrator tự gắn sẵn vào lệnh):** Secret `SESSION_JSON_GZ_B64` chứa 37 cookie `chatgpt.com`/`openai.com` nén gzip+base64 (`9,448` ký tự). Mỗi khi dispatch job gateway lên `TFT Workspace`, orchestrator **phải tự động chèn sẵn** bước giải nén vào `/tmp` (chỉ đọc/ghi trong `/tmp`, phân quyền `0600`, tuyệt đối không in ra log và không commit vào Git):
    `python3 -c 'import os,base64,gzip,pathlib; p=pathlib.Path("/tmp/gw/auth/session.json"); p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(gzip.decompress(base64.b64decode(os.environ["SESSION_JSON_GZ_B64"]))); os.chmod(p,0o600)'`

### B. Multi-Instance `gpt-web-gateway` & Local Codex
- Dùng `tools/swarm-factory/multi_gateway_pool.py` để bật nhiều instance gateway trên nhiều port (`3030, 3031, ...`) với `AUTH_DIR` riêng cho từng tài khoản ChatGPT Web (tránh nghẽn concurrent stream ở mức >6–8 tab/1 tài khoản), rồi truyền `--endpoints` vào `active_learning_labeler.py`.
- Trên Windows, `codex exec` với `-s workspace-write` bị hạ xuống `read-only`; các tác vụ local trên worktree tách biệt cần chạy với `-s danger-full-access -c approval_policy="never"`.

---

## 4. Kết quả đo thật & Những điểm còn yếu (Wave 24–27)

- **`LocalXpReader` (160 PNG Set 19 thật):**
  - `w24 + w25` (`96` ảnh chuẩn `1080p`): **`92/96 (95.8%)`**, có nhãn `77/81 (95.1%)`, `FP_on_None = 0/15`.
  - `w26` (`48` ảnh trên 3 clip mới): **`0/28 (0.0%)`** (`FP_on_None = 0/20`), tổng 9 clip mù **`112/144 (77.8%)`**. Nguyên nhân: HUD của các streamer này bị lệch khung/tỉ lệ nên `DEFAULT_XP_BOX_1080P` cắt trúng ô tỷ lệ shop (`15%`/`10%`); reader từ chối đúng (`0` FP).
- **`ArVisionSession` (mục tiêu scale sau):** `16` ảnh `GslQdjzU0Rk`: `gold=14/14`, `level=13/14`, `xp=14/14`, `occluded=2/2`, độ trễ `p50=99.08ms`, `p95=138.82ms`.
- **`CombatOutcomeModel` (`10` segment thật, `13` round):** `win=11`, `loss=2`, CV `leave_one_video_group_out`: `accuracy = 84.6%`, `majority_baseline_accuracy = 84.6%`, `lift_over_baseline = 0.0`, `balanced_accuracy = 0.5`, `insufficient_minority_class = true`. `mine_combat_loss_segments.py` xác nhận đúng `2` pha thua (`-12 HP @ 6-1`, `-3 HP @ 2-5`) trên toàn bộ `10` segment / `160` frame.
- **YOLOv8 Dataset Bundle (sẵn sàng train Colab GPU):** `145` frames / `1,330` boxes → `119` train (`8` segment) / `26` val (`2` segment), `leakage_check_passed = true` (chưa chạy train GPU trên Colab).
- **CommunityDragon Sync:** API live hiện dừng ở Set 18, chưa có traits Set 19.

---

## 5. Việc tiếp theo ngay khi tiếp quản (Wave 28)

1. Nối `hud_anchor_detector` để suy ra `xp_box` động theo neo HUD cho `LocalXpReader`, kéo độ chính xác trên các layout lệch chuẩn (`w26`) từ `0/28` lên `≥ 90%`.
2. Dùng `TFT Workspace` (`conpty-cloud` + cookie runtime) hoặc multi-port `gpt-web-gateway` để tải VOD Twitch cả trận dài, chạy `mine_combat_loss_segments.py` lọc tối thiểu **`≥ 10` pha thua combat thật** rồi hiệu chuẩn lại `combat_predictor`.
3. Chạy `train_yolov8_board.py` trên Colab Pro GPU từ bundle `145` frames / `1,330` boxes, đo `mAP50` thật và nối weights ONNX vào `board_unit_solver.py`.

## Quy tắc bất biến
- `unknown != 0`; tách rạch ròi `real | synthetic | unknown`; từ chối `holdout-sealed`; không chạm `C:\Users\defu\Projects\tft-coach` (`codex/ram-region-errors`).
- Mọi thay đổi đều phải được **kiểm toán chéo bằng seat khác** và **đo lại hiệu quả trên ảnh/VOD thật** (không chỉ dừng ở unit test).
