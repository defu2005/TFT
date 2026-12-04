# A24 / D001-12 handoff - PREP_ONLY

Branch: codex/native-a24-calibration. Master base: 013450a6d57ad766401660e6999fa92f99cceb42. Read-only native baseline: 6536691da6d5f6b3810454b05938f1968756df29. Date: 2026-12-03. Ownership: native-combat/modules/calibration/** only. Coordinator gave explicit scope; master claims table has only example entry and was not edited. No PR/merge. No background work.

## Verification (Python 3.13.5, local isolated module)

Command: `python3 -m unittest discover -s tests -v` from module. RED: initial discovery 1 error (ModuleNotFoundError calibration), then GREEN 11/11. Added registry hash guard test: RED 1 failure/11 pass (reader invoked), GREEN 12 pass / 0 fail / 0 skip, unittest runtime 0.002 s. Includes all seven requested named tests. No benchmark; no C++ build. Container GitHub DNS unavailable, so local module is not a full checkout; GitHub connector creates branch/objects and verifies byte-identical blob SHAs against local files, then compares remote diff. No Superpowers TDD skill available; manual test-first and fresh verification used.

## Evidence report and frozen synthetic candidate

Data: synthetic only, mock-1, self-authored fixture labels and stdlib PRNG, no external sources. Contract: a24.mock.v1, local only.

- Plan canonical SHA-256: f252995356a60031b2fb5aeade51e4a3d52526d6adb2a02b920fdfcd98842deb
- Calibration canonical SHA-256: 9ddad887347906af6376a504661dedcbd5d0b7a9f0cb8e5a5591ed23ab526ec0
- RNG canonical SHA-256: e6962a603767facc13136384586f4471b6a2b06decd1be5719a9c046f5f2477b
- Registry canonical SHA-256: 8677346208f52090e4d809d1dd0f48e137e756493b2490c82b90b4dc1a516fdd
- Source bytes SHA-256: c149e501ed541d3f72f675233a65e04c044a2ef340c68ebdbd3bca875bae1af5
- Frozen model SHA-256: bebad147ddcdedcdb99b86a2374b7feabb9e7ce9b1fdfe9a867c72674d5a1825

Run README command. Eligible/compared=3/3; chosen scale(2): mismatch=0, unknown=0, excluded=0, first divergence=null. 10 alternative grid points rejected; closest rejected offset(3), absolute interval distance 2, two mismatches, first divergence=a. Synthetic nonidentifiability example raw=2,label=4 supports scale(2) and offset(2); no freeze. The real evidence denominator is unavailable; zero eligible real clips observed, no real comparison, mismatch/unknown/excluded/first divergence N/A. RNG: seeds 100..139, 19/40 events, rate .475, Wilson 95% CI [.329355,.625026], null p=.5, exact p-value .874629, Brier .25. Illustrative synthetic test only, not an equivalence result; no post-hoc seed selection. The null unit test uses deliberately balanced hand labels as a sanity check.

## Audit request / blockers

A03/audit: accept mock freeze hash above as reproducible prototype, not real holdout submission. Real calibration BLOCKED on A01-A05 plus accepted modules/A00 contract. Need authorized independent starting-state provenance and frozen eligible exact/interval observations, split by match/source with holdout inaccessible to A24. Plan hash must be held outside runner by auditor; unique trial IDs do not establish independence; see README for remaining work and hypotheses. No access to holdout labels, video, game RAM/server, private state or paid infrastructure. No integration or fidelity claim. No performance or strength claim. Git commit SHA is given by the remote ref (avoid self-referential hash in handoff).
