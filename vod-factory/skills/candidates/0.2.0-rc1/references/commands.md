# Running the bundled utilities

Requires Python 3.9+, FFmpeg and FFprobe on PATH, NumPy and OpenCV (`opencv-python-headless` or `opencv-python`). No repository, external semantic model, OCR or network is required for local video. The agent must have access to image viewing for Vision labels. If dependencies cannot be installed in the current environment, disclose and use available source images only.

From the skill directory:

```bash
python scripts/vod_scan.py probe clip.mp4 --out run/probe.json
python scripts/vod_scan.py review clip.mp4 --frames 0,60,120 --out run/calibration
# Copy roi-720p-example.json to run/roi.json; inspect actual frame and edit boxes.
python scripts/vod_scan.py scan clip.mp4 --roi-config run/roi.json --out run/scan
python scripts/vod_scan.py review clip.mp4 --frames 590-630 --crop 0.28,0.80,0.82,1 --zoom 2 --columns 2 --rows 5 --out run/evidence/shop1
```

`--frames` is comma-separated inclusive frame indices/ranges, not seconds. Use exact indices in `scan/frame_scan.jsonl`; `clip_us` is relative to the first displayed frame, `source_pts_us` is the original PTS rounded to microseconds. The scanner fails on missing/nonmonotonic timestamps or count mismatch. Duplicate PTS are retained and flagged. No fabricated index/FPS timestamps. `--expected-sha256` checks the source for review. `review` writes lossless individual PNG crops and labeled contact sheets; each `review_manifest.json` records exact frame index, timestamp, crop coordinates and image path. For review requests with more than 240 frames split batches or explicitly increase `--max-frames`; large sheets are rejected. Use smaller crops and 2-6x zoom when reading details. A wide 720p board crop at 6x can be too large; crop individual units.

`scan` outputs `source.json`, `frame_scan.jsonl`, `candidate_index.json`, `scan_status.json`. Frame scores are pixel changes only. `complete` certifies decode/scan count, not semantic review. It retains scores for every ROI on every frame after the first. Thresholds are adjustable candidate proposals; inspect quiet samples and transitions regardless. Every ROI is normalized [x0,y0,x1,y1] and converted to a pixel box with exclusive right/bottom.

## Candidate review batches

```bash
python scripts/plan_review.py run/scan/frame_scan.jsonl --regions gold,level_xp,slot1,slot2,slot3,slot4,slot5 --out run/economy_plan.json
python scripts/plan_review.py run/scan/frame_scan.jsonl --regions board,bench --context-ms 150 --merge-ms 80 --max-frames 120 --out run/board_plan.json
```

Plan groups candidate runs with context and includes quiet periodic anchors. It does not label events. Dense combat may produce one continuous range; split into batches and carry preceding/following context. The review command decodes from the start through the largest requested index; batch adjacent frame ranges to reduce repeated decoding. For very long videos, a trusted exact-PTS seek or lossless segment pipeline may be implemented, but validate segment-to-original frame mapping and do not use approximate seek timestamps as truth.

## Unit evidence crops and measurements

```bash
python scripts/unit_evidence.py clip.mp4 run/unit_annotations.json --out run/evidence/units
```

Input JSON: `{"samples":[{"id":"u1-f60","frame_index":60,"track_id":"u1","group":"same-champion-camera-and-pose","body_box_px":[100,100,140,180],"local_hex_width_px":60,"badge_box_px":[100,75,120,95],"items_box_px":[110,75,160,105],"context_box_px":[80,60,200,200],"body_polygon_px":[[105,110],[130,105],[138,175],[110,178]]}]}`. Coordinates are actual full-frame pixels with exclusive right/bottom boxes; use only manually inspected coordinates. `body_polygon_px` is optional and must isolate model pixels (not background or VFX); color metrics are omitted without a polygon. `local_hex_width_px` is optional; normalized scale is omitted without it. Group by confirmed same champion/model, view and pose; group does not imply known star. Use optional `known_star` only when independently anchored and add a `star_anchor_note`. The script writes per-sample raw crops, a contact sheet and `measurements.json`, descriptive scale/color distributions by group and known tier where available. It never assigns a champion, item or star label. Inspect crops with Vision before interpreting metrics.

## Validate semantic reports

```bash
python scripts/validate_report.py run/report.json --root run
```

Use the output contract; validation checks structural and evidence consistency, not correctness of what an image depicts. Missing fields, unresolved references and mismatched source frame/timestamp fail. All files referenced by report must be inside the run directory. Evidence crops can be raw extracted PNGs or original full frames. Preserve source hash and scan status. For user output, package JSONL and evidence together if requested; do not include unnecessary entire source video or unrelated private data.
