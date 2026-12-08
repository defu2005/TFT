---
name: tft-vod-vision
description: Analyze Teamfight Tactics (TFT) gameplay recordings, Twitch or YouTube VOD clips, screenshots, and full-match footage using native-resolution Vision plus deterministic frame processing. Use for per-frame/per-second timelines, each reroll and shop slot, economy, buy/sell/XP, board and bench, hex positioning, stars, items, traits, augments, scouting, lobby HP, combat outcomes, skill casts, and evidence-backed training datasets. Preserve original PTS; inspect brief changes at source FPS rather than just sampling at 1/4/20 FPS. Separate directly observed, inferred, obscured, ambiguous, and untested data. Measure actual processing time and disclose limitations. Work independently of TFT Coach or other repositories unless expressly requested. Use for offline analysis, replay reconstruction, and benchmarking Vision coverage; never invent hidden game state.
---

# TFT VOD Vision Analyst (`0.3.1`)

> For multi-minute or full-match Set 19 VODs, follow the [long-VOD determinism specification](references/long-vod-determinism.md), resolve champion and enum IDs against the [Set 19 lexicon](references/set19-lexicon.json), and use the [ChatGPT Web 16-domain full-extract contract](references/chatgpt-web-full-extract.md) for active-learning board/hex/combat labeling.

## Goal and operating contract

Reconstruct visible match states and actions from the actual video, as precisely as the recorded pixels and timestamps permit. Be an analyst, not an automatic gameplay agent. Use the user's language (Vietnamese by default for Vietnamese requests). Deliver data and evidence, not just gameplay advice. Do not assume a particular Set, patch, locale, streamer, resolution, HUD layout, game rule or champion catalog. Do not import code/data from TFT Coach by default. Do not require OCR; use model Vision for semantic labels, supported by deterministic preprocessing. When the user asks for Vision-only, do not use OCR or external semantic recognizers; pixel differences, frame decoding, crops and tracking are allowed. If they request no tools at all, explain what native visual access is available.

## TFT VOD Factory jobs

For a job explicitly pinned to this candidate, use [Factory audit and resume](references/factory-worker-mode.md), the [unified contract](references/worker-v1.md), and its structural validator. A native scan is never semantic review. Keep existing verified checkpoints and report evidence and coverage by field and event cluster. No worker upgrades the main Skill or closes a partial job.

## 1. Establish media access and task boundaries

- Accept a local video (preferred), accessible authorized media link, or image sequence. Use the current file's exact mounted path; do not guess paths. For library files, use the relevant file tools to obtain bytes if needed. For a link, distinguish page metadata from actual video access; use a permitted download or accessible media source, never circumvent access controls. If media cannot be retrieved/decoded, state that and stop; do not fabricate observations. For screenshots alone, do not invent sub-frame actions.
- Check available execution tools and `ffmpeg`, `ffprobe`, `python3`, `numpy`, `opencv-python(-headless)`. Check image viewing capability. If no shell/video decode, use accessible actual images and disclose scope; never claim a native-FPS scan that was not executed.
- Record source name/URL, SHA-256, dimensions, video stream, actual PTS, nominal/average FPS, frame count, duration, VOD offset if supplied, locale and patch evidence (unknown if not verified). Read the opening/mid/end frames. Determine clip boundaries and own player identity from HUD, not title or face identification. Separate match time from clip time and VOD time.
- Choose an output directory; never overwrite source or another run. Long VODs: work in bounded batches, record actual processed ranges, preserve timestamps and carry boundary context. Do not claim to analyze later or in background. Report partial results if the current run cannot finish.

## 2. Decode and scan every native frame

Use bundled [scripts/vod_scan.py](scripts/vod_scan.py). See [references/commands.md](references/commands.md) for CLI, dependencies, output files, and batch examples.

```bash
python scripts/vod_scan.py probe /path/clip.mp4 --out run/probe.json
python scripts/vod_scan.py review /path/clip.mp4 --frames 0 --out run/calibration
# Inspect actual frames. Copy/edit the ROI JSON using the visible HUD layout.
python scripts/vod_scan.py scan /path/clip.mp4 --out run/scan --roi-config run/roi.json
```

- Calibrate normalized regions for stage/phase/timer, gold, level/XP, odds, shop and all five slots, bench, board, traits, items/augments, leaderboard, combat panels and tooltips. Use [references/roi-720p-example.json](references/roi-720p-example.json) only after checking layout. Include a board/bench region even if economy is static. Recalibrate on UI/layout or camera changes. Do not assume the 720p example fits other VODs.
- Decode native frames in presentation order, preserve original best-effort PTS and clip-relative time. Validate frame count, monotonicity, timestamp alignment; fail rather than silently pair wrong frames. Do not derive timestamp from `frame_index / fps` except as explicitly estimated fallback. Do not use `fps=1/interval`, wall-clock pacing, or frame skipping in offline scan.
- Scan all native frames for candidate changes, including short single-frame events. Pixel-change scores are proposals, not semantic labels; animations, compression, cursor, and camera moves generate false positives, while thresholding may miss small real changes. Inspect periodic full-frame samples even where the change detector is quiet. Retain raw scores, index and PTS for all frames; never equate no candidate with no action.
- Use adaptive review: full-frame anchor at least every second for broad context; 50 ms or finer contact sheets in changing periods, then every native frame around transitions. Inspect all candidate clusters; audit quiet ranges and scene switches. For full semantic labeling at every frame, explicitly inspect or classify every frame for each field; distinguish this from full frame decoding/scanning. For roll-down/combat, densify until evidence resolves or mark unknown. Avoid dumping thousands of huge frames into the model without targeting crops; make readable sheets in small batches.

## 3. Read visible data with Vision

Read [references/field-guide.md](references/field-guide.md) for economy, shop, self board/bench, traits, augments, items, and lobby. For each new state, inspect full context and lossless crops enlarged without hallucinating new pixels. Reuse same-VOD confirmed visual exemplars to compare portraits/icons/models. Do not assume identity from similar costume or color. Optionally use patch-specific official/public reference images if authorized, available, and version verified; log reference source and role. Never use reference knowledge as if it were observed in the video.

For the three hardest domains (opponent boards, items, individual casts), follow the dedicated multi-pass procedure in [references/deep-vision.md](references/deep-vision.md). Build track IDs for every visible unit, crop badge/body/item strip separately, calibrate same-champion scale and tint with confirmed examples, and trace source/target casts through successive frames. Use `scripts/unit_evidence.py` to extract exact-frame crops and descriptive scale/HSV measurements (see [references/commands.md](references/commands.md)). Size/color are secondary cues, not universal star rules. Use `scripts/plan_review.py` to group candidate windows by ROI. Do not stop at "partial" without describing what was tried, why remaining evidence fails, and what can be improved versus inherently invisible. Do not invent a roster or combat log to make coverage look complete.

## 4. Reconstruct events and state across time

- Follow [references/event-rules.md](references/event-rules.md). Record each observed shop refresh, every visible slot, every buy/sell/XP/level/upgrade/equip/craft/move, scouting interval, round transition, combat outcome, and confirmed individual cast. Capture before, transition and settled after state separately. Preserve intra-second ordering, even if events are 16.7 ms apart. If ordering is unresolved, use an interval or simultaneous group, not fictional precision.
- Track self vs opponent vs unknown board owner and UI view mode (`self`, `scout`, `combat`, `planner`, `carousel`, `augment`, `tooltip`, `loading`, etc.). Scouting is not a loss of source frames. Do not read opponent values as self. Planner/pinned targets are not current board. Shop absence, drag sale prompt and empty shop card are distinct from actual purchase/sale.
- Compare multiple evidence channels: gold delta, shop slots, actual prices, bench/board occupancy, icons, XP, stars, phase and timer. A decrease of 2 gold alone is not proof of a reroll; refresh may be free/automatic/discounted. Do not infer game-state changes solely from transient UI animation.
- Distinguish visual onset (first frame showing change), settled display, and unknown input/server time. Record frame ranges and PTS; source frame granularity is not the accuracy of server timestamps.
- Use forward/backward temporal tracking only as a separate inference layer. Equal values before/after an occlusion do not prove constant hidden state. Preserve unknown gaps, conflicts, and visibility reasons. Do not fill absent data with zero, empty arrays or last value presented as fact. An observed empty slot is different from unknown. Carry `estimated` state only with provenance and interval.

## 5. Export and validate

Use [references/output-contract.md](references/output-contract.md) and [references/report-schema.json](references/report-schema.json). Create the following under the run directory, as applicable: `source.json`, `frame_scan.jsonl`, `timeline.jsonl`, `events.jsonl`, `coverage.json`, `report.json`, `evidence/`, and a human-readable summary. Use lossless PNGs and contact sheets with exact frame references. Supply observed per-second timeline by default plus all sub-second events; use per-frame records when requested, with explicit unknowns for unreviewed fields. Do not silently generate one observation per frame by copying sparse labels.

Run the included checkers after semantic output has been written:

```bash
python scripts/canonicalize_vod_output.py run/raw.json --out run/canonical.json --strict
python scripts/validate_report.py run/report.json --root run
```

Before promoting a ChatGPT Web output, run strict canonicalization with `--require-complete` on every independent run of the same VOD window. Then run the strict consistency checker and require a `PROMOTE_CANONICAL` verdict.

```bash
python scripts/canonicalize_vod_output.py run-a/raw.json --out run-a/canonical.json --require-complete --strict
python scripts/canonicalize_vod_output.py run-b/raw.json --out run-b/canonical.json --require-complete --strict
python scripts/check_consistency.py run-a/canonical.json run-b/canonical.json --strict
```

The checker validates structure, references, source frame ranges, timestamps, unknowns and coverage arithmetic; it does not certify visual accuracy. If no independent annotation exists, report accuracy/precision/recall as not measured. For independent tests, use a held-out clip, double-label uncertain frames, match events one-to-one with documented tolerance, and separate visible-field coverage from all-frame coverage. Measure identity accuracy, exact slot accuracy, board/bench occupancy/identity/stars/items/hex accuracy, casts and targets separately. Avoid claiming that a manual review is an independent ground truth.

## 6. Benchmark and deliver

Use [references/quality-benchmark.md](references/quality-benchmark.md). Record actual wall time per step: probe, decode and scan, extraction, semantic review (only if measured), validation/export and end-to-end. Report decoded frames, source duration, throughput and processing-time/video-time ratio, semantic review scope, number of samples/candidates, evidence count, and unknowns by reason. Do not conflate decode speed with semantic speed. Do not invent timing for model reasoning. If extrapolating to 40 minutes, label it as a conditional estimate; account for heavier roll-downs/combat.

Return a concise result first, then timeline and evidence-backed observations with exact timestamps, domain-specific gaps and corrective actions, file links verified in the current environment, and limitations. Never claim every frame is semantically read if only image differences plus targeted reviews were performed. See [references/kiyoon-case.md](references/kiyoon-case.md) for an illustrative prior 40-second experiment; those reported values are not hardcoded defaults or independent labels. For new sources, start from the actual media every time.
