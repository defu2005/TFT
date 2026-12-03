# A01: native combat video ingest

Standalone offline Python CLI. D002-F001: emits strict `tft.combat.frames.v1` plus a separate module-local `a01.media_ingest.receipt.v1`. This is a candidate for A00/A04/A23 review, not a change to the shared contract. No game labels, source authentication, combat-zero inference or real fidelity certification.

## Dependencies and use

Python >=3.11, FFmpeg/ffprobe on PATH, PNG encoder, H.264 (libx264) and FFV1 encoders for tests. Verified on Python 3.13.5 and FFmpeg/ffprobe 7.1.5. No pip or network required.

```sh
cd native-combat/modules/media
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s tests -p 'test_timestamp_regression.py' -v
mkdir -p scratch
ffmpeg -v error -f lavfi -i 'testsrc2=size=64x48:rate=24' -frames:v 4 -c:v libx264 -bf 0 -video_track_timescale 12288 scratch/test.mp4
python3 ingest.py scratch/test.mp4 scratch/example --sha256 "$(sha256sum scratch/test.mp4 | cut -d' ' -f1)" --kind synthetic
```

For authorized real footage, obtain original bytes with the provider's download function, verify an independent SHA-256, and declare source ID, rights, set and exact patch. Unknown patch remains blocked by existing validation. Omit unknown cut offset rather than assuming zero. Keep private media, receipts and large frames outside Git or in ignored scratch. Never disguise real footage as synthetic.

```sh
python3 ingest.py "$LOCAL_CLIP" scratch/clip-001 --sha256 "$EXPECTED_SHA256" \
  --kind video --source-url "$SOURCE_ID" --rights "$RIGHTS" \
  --set "$SET" --patch "$PATCH" --cut-offset-ms "$CUT_OFFSET_MS"
```

## Canonical manifest and separate receipt

`manifest.json` has exactly `schema`, `video_sha256`, `stream` (`width`, `height` only), and `frames`. Each frame has exactly `index`, `file` (`frame-%06d.png`), `pts_ms`, `relative_ms`. `pts_ms` is the exact decimal value of the actual FFprobe `best_effort_timestamp_time` string times 1000, not a new division of raw ticks. `relative_ms` is the difference from the first represented `pts_ms`. Values are fixed-point decimal strings; no float, tolerance, FPS interpolation or combat-zero inference. At 24 FPS, 0.041667 s becomes 41.667 ms; with first PTS 41.667 ms and next 83.333 ms the relative value is 41.666 ms. Raw rational timestamps may differ from represented decimals by rounding at the FFprobe boundary.

`receipt.json` is a module-local ingest record, not an A00 shared schema. It binds exact input SHA-256, size, frame count, manifest SHA-256 (written bytes), stream codec/index/dimensions/time_base, duration, source declarations, and per-frame index/file/raw integer `pts`, original FFprobe decimal string and PNG SHA-256. `source_mapping.verified` is always false; `kind` is `unknown` or `declared_contiguous_offset`. `cut_offset_ms` and `source_ms` are null when unknown; otherwise `source_ms` is declared offset plus represented relative time. The source offset is caller-declared, not a verified mapping to an original file. Raw ticks/time_base remain available for exact rational verification. For a remux or derivative, supply separate external original/clip hashes, packet/PTS mapping and verification; the ingest CLI cannot certify those from clip bytes alone. Source eligibility is always false at ingest. The CLI stdout summary retains the prior fields; `extract()` now returns the strict manifest.

## Fail-closed behavior

Local MP4/MOV/Matroska/WebM only. Existing limits unchanged: 512 MiB, 120 seconds, 14400 frames, 4096*2160 pixels/frame and sufficient free disk. Select the first video stream, no autorotate/resizing/resampling. Verify raw PTS equals best-effort integer PTS, constant dimensions, monotonic PTS, declared frame count if present, and exact rational FFmpeg showinfo PTS vs FFprobe. Recheck input bytes, PNG sequence/signature/hashes. Publish manifest, receipt and PNG together only after validation in a temporary directory. Do not overwrite existing output. Some valid edit-list clips may be conservatively rejected. FFprobe decimal representation is an additional output requirement, not a tolerance for raw validation. Trusted source hash and independent annotation are still required for evidence.

## F001 verification

See F001-HANDOFF.md and tests/test_timestamp_regression.py. The four fixtures (24 FPS, 60 FPS, VFR and nonzero PTS) exercise the actual CLI with independently checked FFprobe values. The existing tests retain their validation assertions, with receipt metadata assertions migrated to the separate file. All media and logs remain outside Git. The two previously delivered real clips were not regenerated.
