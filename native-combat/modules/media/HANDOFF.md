# A01 handoff: media ingest / FFmpeg

- Branch: `codex/native-a01-media`; base master `013450a6d57ad766401660e6999fa92f99cceb42`; native baseline read-only `6536691da6d5f6b3810454b05938f1968756df29`.
- Agent: ChatGPT, 2026-12-03. Owned directory `native-combat/modules/media/` only. Status: PASS_SCOPE for local/synthetic ingest and bounded public GitHub repository binary transfer; BLOCKED for authorized real TFT video/Drive or issue attachment transfer and G1. Independent acceptance belongs to the original audit chat.
- Read AGENTS, agent ownership/branching/claims/handoff/verification/hygiene/conflict/data-contracts and native baseline source, tests, fixtures, tools and design. No claims edits or shared schema/build changes. No other branches modified, no PR/merge, no background processes.

## Implemented

`ingest.py`, tests, README and local ignore rules. Local SHA-256 verified before/after; metadata validation and provenance declarations; strict ffprobe/ffmpeg error/count/PTS cross-check; integer ticks plus rational time base, relative and optional source cut offset; PNG hashes; atomic staged output; size/duration/count/disk limits. VFR preserves individual frame PTS. `tft.combat.frames.v1` baseline fields preserved with additive metadata. Unknown offset null, no real-evidence eligibility claim. No direct provider downloader inside CLI; local route in README.

## Verification

Python 3.13.5, FFmpeg/ffprobe 7.1.5. RED: `python3 -m unittest discover -s tests -v` before implementation: 10 failures, exit 1 (missing module/CLI; after correcting test discovery to report an assertion rather than an import error). GREEN: same command after implementation: 10 passed, 0 failed, 0 skipped, exit 0 (initial green 8.980 s). Real FFmpeg synthetic fixtures: VFR MKV 0/40/120 ms; shifted PTS 80/120/200 ms maps to 1500/1540/1620 ms; wrong hash, missing clip, 121-second refusal, deliberately truncated fast-start H.264 MP4, missing PNG after real FFmpeg (fault injection), missing video metadata, existing output preserved, valid H.264 MP4. See tests for reproduction. Full unrelated repo test suites not run: container cannot resolve github.com for full checkout. GitHub connector verified master and creates branch/commit via Git data API. Module tests run in isolated local workspace; remote bytes must match local Git blob hashes.

## Actual raw-transfer and decode proof (NOT TFT footage)

Public test media from `web-platform-tests/wpt`, repository [BSD-3-Clause license](https://github.com/web-platform-tests/wpt/blob/master/LICENSE.md). Retrieved with GitHub `fetch_file(encoding=base64)` in this session, decoded into ignored scratch, verified the Git object SHA independently before decoding. Manual bounded byte transfer only; not proof of a large-file bridge. Two initial manual copy attempts failed checksum/padding and were rejected; successful exact transfer used run-length encoding of repeated Base64 A characters. No media committed.

| Source | Bytes | Git blob SHA | SHA-256 | ffprobe / decode |
|---|---:|---|---|---|
| [four-colors.mp4](https://github.com/web-platform-tests/wpt/blob/master/webcodecs/four-colors.mp4) | 709 | 95a7df6411398bf4c9b6fcb981a3dd5f4784988b | c8c15b44a2a29f721102ae63f5b1f27709fa1aae371d5b71f2fa2c37fa8f4c16 | AV1, time_base 1/24000, duration 0.041708 s, 1 declared frame; container 1920x1080 but decoded 320x240. A01 rejects mismatch. Standalone FFmpeg decoded 1 PNG; visually verified four color regions. |
| [rgb100.webm](https://github.com/web-platform-tests/wpt/blob/master/media/rgb100.webm) | 582 | 470cf5bbeedfc7aba3c445ac53d3b453c01c80d1 | 2cc6dca905292bf298ecb51e0d7095289b8674af711cea5af3638691b219d122 | VP8, 100x100, time_base 1/1000, duration 0.600000 s; A01 passed 3 frames at 0/200/400 ms. First PNG SHA-256 6aa5a6d760b997f9377cb4dba713bbc4ebec858802162ea4f0ab40a288e91ed2. |

Locally generated CFR MP4: 3202 bytes, SHA-256 82e2f0d458cc7a74cbee6e3c14214ee9633b44628747bebd8f88bc3942e28680; H.264, 96x64, 1/12800, duration 0.120000 s, 3/3 PNGs at 0/40/80 ms, first PNG SHA-256 4a7cebd72e15c36351fd023dbe5de7fc4ce1144e52820bfaf6a06d4ceee91b7a. Repro: `ffmpeg -v error -f lavfi -i 'testsrc2=size=96x64:rate=25:duration=0.12' -c:v libx264 -movflags +faststart scratch/local-cfr.mp4` then use README CLI. Exact encoded bytes may vary by tool version. An exploratory VFR MP4 generated with last PTS at the edit-list end was correctly rejected for declared 3 vs probed 2 frames; VFR MKV fixture passes and no timestamps are altered to force a pass. This conservative handling is an explicit known limitation for some valid edit-list or metadata-mismatched files.

## Blockers / data request

Google Drive project VOD folder found, direct folder fetch and parent-filter search both returned 0 children. Targeted video search did not identify a TFT video file; no suitable user-attachment link in the 7 returned repository issues. No Drive or GitHub issue attachment raw download attempted without a grounded video target. Do not claim the authenticated file reference-to-container path works. No permission or sharing changes. User: provide one authorized original TFT combat clip <=120 seconds, exact set/patch, provenance/rights and trusted SHA-256, preferably in the existing Drive folder, or local upload to the session. For cuts also provide original hash and known offset. No private Drive link stored in repo. Real eligible/compared/mismatch/unknown/excluded events: NOT RUN (no labels); no mechanics or OCR accuracy claim. Performance benchmark not run; this is correctness-focused ingestion.

## Audit request / reproduction

From branch at the submitted commit run `cd native-combat/modules/media && python3 -m unittest discover -s tests -v`; compare module diff to base and inspect README contract. Re-fetch public samples by blob SHA and compare actual decode rather than trust container dimensions. Check no media/credentials or unrelated files are committed. A02/A03 may read frame manifests but must independently validate labels; A00 must review integration contract. Real acceptance remains BLOCKED pending source.
