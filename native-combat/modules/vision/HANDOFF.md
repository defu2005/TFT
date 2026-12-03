# A02 handoff — Vision prototype

- Task: A02, branch `codex/native-a02-vision`, base `013450a6d57ad766401660e6999fa92f99cceb42`, baseline read-only `6536691da6d5f6b3810454b05938f1968756df29`, date 2026-12-03.
- Status: PREP_ONLY (synthetic functional scope); BLOCKED_REAL. Acceptance belongs to parent auditor. No PR/merge/background work.
- Owned files: `native-combat/modules/vision/**` only. Latest master and claims checked; no other branch changed. A01 branch at master base when checked, no real handoff. A00 shared contract not assumed.

## Implemented

Independent Python/OpenCV CLI, profile validator, manifest v1 reader, image/crop SHA-256, original decimal PTS, rectangular bar/anchor extraction, slot projection, conservative tracklets, strict bitmap OCR with unknown handling, display-only popup continuity, coverage and crop gallery, exact-label metric tool. Local observation/profile/metrics v1 only. Synthetic reference profile and hand-authored small test labels, fixture generator. No exact HP or hidden values, no hit reconstruction/attribution, no real damage-type inference, no real TFT calibration, no ML training.

## Verification (local isolated module, not full repo checkout)

Python 3.13.5, OpenCV 4.13.0, NumPy 2.3.5; direct Git transport failed DNS; connector used for Git operations. Dependencies declared. No subagent tool available for independent code review; self-review only, audit requested.

- RED: `python3 -m unittest discover -s tests -v` with empty skeleton: 12 tests, 4 failures, 8 errors, exit 1; features not implemented. GREEN: 12 passed. Additional tests: 17 tests, 2 failures before duplicate-slot and candidate damage type safeguards; other new regression cases passed. Final GREEN: 17 passed, 0 failed, 0 skipped. Test command and demo repro in README. No engine test claims or performance benchmark; module is Python and not speed optimized.
- Synthetic demo two frames (180x100), 10 independently specified crop/field labels (same author, no independent human annotator). 9 known, 1 unknown HP occlusion, 9 TP, 0 FP, 0 FN, 0 missing, 0 abstentions on known labels; precision 1.0, recall 1.0, abstention rate 0.0 on nine known labels only. 1/10 emitted observations null; unknown label excluded from metrics. Gallery has one occluded HP crop. This tiny synthetic sample is not real-game accuracy or holdout. No post-hoc tolerance/seed changes. Tests separately exercise crossing, occlusion, overlap, incorrect values, invalid PTS/hash and missing anchors.
- SHA-256 of demo manifest `0e1eac2a5e53628a9096e4c3044faf2f4104312ebf04cb4ce9de17ab15536562`; profile `71862128b3e0817b9526eb007f0304fcb6de57c2d603cc788e01916ead39273c`; labels `63f7c40cc6407ded5fef0f21587dbf58ac2066ae3102d2dc3c6bc2c3c6010db3`; observations `b777ede87209492c44a367cb34bf0b35e4828cd32bf208de700251b403543662`. Generated images/logs not committed. PNG encoder differences may change manifest/output hashes on other OpenCV builds.
- DATA_KIND synthetic; PATCH null; rights original hand-drawn fixture; REAL_EVIDENCE eligible=0, compared=0, mismatch/unknown/excluded not measured, first divergence N/A. No real precision/recall.

## Audit request / remaining risks

Review false-positive color/geometry hypotheses, ambiguous association, malformed input, evidence hash/PTS preservation and metric definitions independently. Strict synthetic bar/glyph detector does not yet recognize actual TFT rendering; unknown when no anchor initially detected is not exhaustively emitted. No true identity recovery across indistinguishable crossing, no real popup attribution or temporal event counting. Synthetic shield and color are toy conventions. Metrics on full held-out frame crops required before production use. A01 + A03 need source rights, real frames, independent labels; align contracts with A00/A04 only after audit. Do not integrate based on synthetic success.
