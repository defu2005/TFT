# `packages/local-vision` (`tft_local_vision`)

Custom zero-Tesseract local Vision perception pipeline for `defu2005/TFT`.

## Core Components

- **`DirtyRegionTracker`** (`tft_local_vision/dirty_region.py`): computes normalized mean-L1 region deltas across `gold`, `level`, and `shop` strips with `max_age_ms` expiry so static frames are skipped cleanly.
- **`DigitTemplateModel` & `LocalHudVisionReader`** (`tft_local_vision/digit_reader.py`): zero-mean unit-L2 normalized cross-correlation (NCC) digit classifier with NumPy matrix acceleration and exact pure-Python fallback parity. Zero external subprocess/Tesseract calls.
- **`IconIndex`** (`tft_local_vision/icon_matcher.py`): spatial-RGB + 24-bin histogram cosine matcher with strict `min_score` and `min_margin` abstention plus JSON `.save()` / `.load()`.
- **`LocalVisionPipeline` & `to_hud_snapshot`** (`tft_local_vision/pipeline.py`): unified per-frame orchestrator with immutable dirty-region skip cache, explicit `evidence_kind` validation (`real` / `synthetic` / `unknown`), and Coach-compatible snapshots.

## Non-Negotiable Guarantees

- **`unknown != 0`**: undetected HUD frames and unreadable/ambiguous fields strictly return `None` (`hudGoldUnknown=True`, `hudLevelUnknown=True`, `unknown=True` on shop icon slots) — never coerced to `0`.
- **Zero Tesseract / subprocess**: no external OCR binary is invoked during inference.
- **Disjoint calibration/holdout**: shipped `tft_local_vision/models/set19-digits-v1.json` is trained strictly on real `calibration` frames (`split="calibration"`).

## Calibration Benchmark (`calib_truth_v3.json`, 88 frames / 11 VODs)

Run `benchmark_local_vision.py`:
- Latency: **`p50 = 1.77 ms`**, **`p95 = 4.32 ms`**, **`p99 = 5.29 ms`** (`< 15 ms` target)
- Accuracy: `pos_ok = 68/74`, `neg_ok = 14/14`, `bal_acc = 0.959`, `wrong = 1`, `abstain = 5`, **`coercions = 0`**

## CLI Tools

- **Persistent JSONL stdio bridge**: `python packages/local-vision/scripts/local_vision_bridge.py [--once <frame.png>]`
- **Offline Data Dragon indexer**: `python packages/local-vision/scripts/build_ddragon_icon_index.py --input-dir <icons/> --output <index.json> --manifest-out <manifest.json>`
- **Holdout Gate G1 evaluator**: `python packages/local-vision/scripts/eval_local_vision_holdout.py --truth <holdout_truth.json> --receipt-out <receipt.json>`
