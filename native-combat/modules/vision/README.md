# A02 — Offline board / bar / damage vision (prototype)

Independent module, Python 3.11+, compatible with baseline `tft.combat.frames.v1` manifest. All currently tested images and templates are synthetic; no real TFT accuracy or combat-event claim. No client interaction or hidden information.

## Install and run

From `native-combat/modules/vision/`:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python3 -m unittest discover -s tests -v
mkdir -p scratch
PYTHONPATH=. python3 tests/make_demo.py scratch/demo
python3 vision.py extract scratch/demo/manifest.json fixtures/synthetic-profile.json scratch/demo-out
python3 vision.py evaluate scratch/demo-out/observations.jsonl fixtures/synthetic-labels.json scratch/demo-metrics.json --fields board_slot hp_bar_fraction mana_bar_fraction shield_bar_fraction displayed_damage damage_type
```

Output directories and evaluation report must not already exist. Media/crops stay in scratch. The demo creates two synthetic PNGs; its `video_sha256` is a synthetic fixture token, not a hash of a real video. For a real authorized clip use A01's original manifest (schema, video SHA-256, stream dimensions, frame index, filename and original `pts_ms` as decimal string; optional per-frame SHA-256 checked). Actual file bytes are hashed. Reject unsafe filenames, missing frames, bad sizes, nonmonotonic/nonfinite PTS and invalid profiles. An `INCOMPLETE` marker prevents evaluation of partially extracted data. The CLI does not fetch video from the network.

## Local contract (not yet A00 shared contract)

`extract` uses an explicit `tft.vision.profile.v1` JSON; dimensions and RGB palettes, bar offsets, slot centers and radii, damage popup ROI and fixed pixel glyph templates. Use the provided profile only with synthetic frames. A separately calibrated `candidate_video` profile requires a pinned patch and exact frame dimensions; cannot establish source rights or real correctness by itself. Actual TFT UI, fonts, camera, bar styles and geometry are not yet calibrated. No default set or patch.

Each JSONL row has schema `tft.vision.observation.v1`, frame_index, pts_ms (unchanged string), track_id (local tracklet, not champion ID), field, value or null, bbox `[x,y,width,height]` in source pixels, confidence (binary heuristic acceptance score, not probability), occluded (possibly obscured/unreadable, not proof of cause), reason, source_kind, patch, and evidence hashes/references to source frame and crop. For known fields reason is null. All coordinates are zero-based, half-open rectangles. The output includes `coverage.json`, `error-gallery.json` with crop refs for abstentions, and crops; evaluation errors contain prediction/label records with crop refs if available. Missing predictions have label bbox but no generated crop. `coverage` counts emitted observations only, not recall over all units: entirely missed anchors/popups need independent labels to expose misses.

- Anchors: connected components of configured rectangular border; reject merged/partial/invalid contours. Bars: contiguous full columns of known foreground or empty color; return visible fill fraction only, never exact HP/mana/shield amount. Occluded/invalid pixels => null, not zero. A visible empty bar can be 0. A disappeared prior anchor emits null rows with its retired prior bbox, explicitly not current position.
- Slots: nearest calibration within radius only if unique; reject multiple tracks claiming same slot. This is visual anchor projection, not proof of engine occupancy. Motion/scene changes beyond calibrated limits can break associations.
- Tracks: unique mutual association within configured frame-to-frame radius; ambiguous/missing tracklets retired, no forced re-ID after crossing. New tracklet != new unit. A fast swap that is visually indistinguishable cannot be guaranteed detectable; no validated real motion model.
- Popups: union of configured color masks grouped before exact template matching; mixed color, irregular geometry or unknown glyph => null. Even a readable number is a **display sample**, not an HP loss or attack event. Stable popup_id only for plausible adjacent equal-value/color display continuity; first_seen_pts_ms is observed time, not hit time. No deduplication into hits; do not sum across frames. Perfectly overlapping or concatenated indistinguishable glyphs may be impossible to detect. No attacker/target attribution yet, even for isolated popups. Synthetic damage_type only fixture color class; candidate_video mechanical type remains null with display_color_class separately recorded. No inference of exact damage type from unverified palette.

## Evaluation

Hand-authored `fixtures/synthetic-labels.json` describes test crops independently of detector output (same developer, not external annotator/holdout). Exact frame/field/bbox match, known correct value = TP; wrong value = FP+FN; missing/abstained known label = FN; unmatched nonnull prediction/duplicate = FP. Unknown truth is excluded from precision/recall but counted separately; a prediction on unknown truth is an error for review, unscored. Precision=TP/(TP+FP), recall=TP/known labels, abstention=abstained known labels / known labels. Missing counts separately. Undefined denominators produce null. Explicit field scope required; for partial frame scope prepare a frozen subset outside this module (do not tune after results). The supplied demo label scope covers both frames and all fields. Evaluation is exact matching, not calibrated IoU or probabilistic real-data scoring.

## Next dependencies / limitations

A01 must deliver authorized source, manifest, patch, usable frames; A03 must label independent calibration and held-out crops, including unknowns and missed detections; A00/A04 define shared observation/evidence adapters. Need real ROI/board calibration, resolution/UI handling, anti-aliased/compressed glyph classifier, occlusion and tracking evaluation, damage popup attribution and independent test set. No claim about real TFT OCR or G1/G2. Current status PREP_ONLY / BLOCKED_REAL. See HANDOFF.md.
