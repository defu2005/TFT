# Wave 5: Evidence Pipeline, Colab Pro GPU Budget & Skill Standardization

This document defines the Wave 5 operating specification on `integration/monorepo-v2`.

---

## 1. 5 TB Google Drive `TFT-Evidence/` Layout & Git Separation

Raw media (VODs, `.tftsnap`, HUD crops, checkpoints) must **never** be committed to Git. Canonical storage lives on the 5 TB Google Drive under `TFT-Evidence/` (folder IDs registered in [`contracts/evidence-drive-folders.json`](../contracts/evidence-drive-folders.json)):

| Drive Folder | Purpose | Split Policy |
|---|---|---|
| `vods/` | Raw authorized Twitch/YouTube VODs & full frames | `calibration` / intake |
| `holdout-sealed/` | Independently sealed evaluation matches (`real` only) | Never tuned on; rejects `synthetic` |
| `ocr-crops/` | Deduplicated HUD ROI crops (`shop`, `gold`, `level`, `hp`, `bench`) | Calibration / training |
| `labels/` | Validated `tft.vod.input.v1` / `tft-vod-vision` JSON outputs | Paired with `sha256` + PTS |
| `manifests/` | Remote backup of Drive manifest snapshots | Audited against `manifests/evidence/` |
| `checkpoints/` | OCR & Colab Pro model weights | Versioned by dataset `sha256` |

Use [`scripts/evidence/drive_manifest.py`](../scripts/evidence/drive_manifest.py) to upload via authenticated local `gdrive`, compute `sha256`, and verify strict `synthetic` vs. `real` separation before committing manifests.

---

## 2. Colab Pro Finite GPU Budget Policy

Google Colab Pro GPU compute units are finite and must be spent **only where GPU parallelism creates high leverage**:

- **Allowed on Colab GPU:**
  1. Batched HUD OCR neural training / temperature & threshold calibration on deduplicated `ocr-crops/`.
  2. Large-scale vectorized self-play or batched inference after deduplicating identical frames (`sha256` / perceptual hash).
- **Forbidden on Colab GPU (run on CPU / free ChatGPT Web / Codex Luna):**
  1. VOD downloading, `ffmpeg` frame extraction, ROI cropping, or JSON/manifest validation.
  2. LLM vision labeling (route to **ChatGPT Web `GPT-6.2 Sol Extra High`** + **OmniRoute `tft-sopen-vision`**).
  3. Unbounded polling loops or idle runtimes — Colab notebooks must **auto-checkpoint to `TFT-Evidence/checkpoints/`** after each epoch/batch and call `runtime.unassign()` on completion or error.

---

## 3. `tft-vod-vision` Skill Standardization Plan (`0.2.0-rc1` -> `0.3.0`)

To eliminate run-to-run drift when ChatGPT Web (`GPT-6.2 Sol Extra High`) labels long TFT Set 19 VODs:

1. **Fixed Stage-Window Chunking:** Split long VODs into deterministic overlapping stage windows (e.g., `Stage 2`, `Stage 3`, `Stage 4`, `Stage 5+`, `60s`–`90s` per bundle, ≤24 frames per packet) with explicit `[start_ms, end_ms]` and `video_sha256` headers so each chat turn stays concise and avoids per-session tool-read throttling.
2. **Bundled Canonical Set 19 Enum Lexicon:** Embed canonical unit IDs, item IDs, augment IDs, and trait names directly inside the skill bundle (`references/set19-lexicon.json`) instead of relying on open-ended memory recall.
3. **Mandatory In-Session Self-Validation Gate:** Before emitting final JSON, Code Interpreter must run `validate_report.py` + `audit_bundle.py` (bundled in the ZIP), verifying monotonic timestamps, schema compliance (`contracts/vod-input-v1/tft.vod.input.v1.schema.json`), and rejecting ungrounded `0` fills.
4. **Deterministic Tie-Breakers & Strict `unknown != 0`:** Specify exact rules for missing/occluded HUD regions (emit `unknown` + confidence/reason; never coerce to `0`) and round-transition boundaries.

---

## 4. Two-Stage 24/7 Automated VOD Collector Architecture

To collect Set 19 VOD metadata continuously without placing personal Google Drive OAuth tokens inside Codex Cloud sandboxes:

1. **Stage 1 — Cloud Discovery & Queueing (Codex Cloud `GPT-6 Luna` / Codex Automation):**
   - Runs on `defu2005/TFT` (`integration/monorepo-v2`) to discover, normalize, and deduplicate public Twitch/YouTube TFT Set 19 VOD metadata into `compute-queue/vod-intake/` (and validate manifests). Zero media binaries or secrets in Git.
2. **Stage 2 — Local Authenticated Drive Bridge (Windows Host):**
   - Consumes `compute-queue/vod-intake/`, downloads approved clips locally or to Drive staging, uploads to `TFT-Evidence/vods/` via `gdrive`, records `sha256` + `drive_file_id` via `drive_manifest.py`, and rotates work items to the **ChatGPT Web Persistent-Tab Watcher** (`vod-factory/tools/chat-worker/chat_worker.py`).
