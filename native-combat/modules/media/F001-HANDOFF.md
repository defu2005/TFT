# D002-F001-IMPLEMENT | A01 handoff

Status: CANDIDATE_PENDING_INDEPENDENT_AUDIT. Old candidate/parent 684e3b3bebcb12e0e0e9779d5a330736d2f43530. Only native-combat/modules/media changes. No merge or shared contract edits.

RED: original F001 regression re-run against Git blob feb146739a07a9b9413848bfd40840b46fc38812 (verified exact bytes), 4 tests, 8 failing assertions, 0 errors/skips, 4.301 s, exit 1. Expanded tests of strict keys and receipt, full suite against old CLI: 14 tests, 19 failing assertions, 0 errors/skips, 13.079 s, exit 1. No production code written until both RED runs.

GREEN: Python 3.13.5, FFmpeg/ffprobe 7.1.5. `python3 -m unittest discover -s tests -v`: 14 tests, 14 pass, 0 failures/errors/skips, 12.750 s, exit 0. Original 10 tests retained, metadata assertions moved from manifest to receipt; four timestamp regressions retain exact Decimal comparisons and add strict structure and receipt checks. No tolerance or decoder validation weakened. The old candidate remains the parent, not overwritten.

Canonical absolute = Decimal(FFprobe best_effort_timestamp_time) * 1000; relative = represented absolute minus represented first absolute. Raw ticks and time_base are still checked exactly against FFmpeg and stored separately. Receipt format is local, source offset mapping declared/unverified; remux verification needs external original bytes and separate receipt. Unknown real patch validation remains unchanged. No real clips rerun, no real fidelity claim. No private data, media or labels committed. Logs and real CLI-generated synthetic sample artifacts are delivered outside Git for A04/A23. Independent audit and integration authorization remain outstanding.
