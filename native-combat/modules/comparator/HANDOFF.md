# Handoff: A04 independent comparator

- Date: 2026-12-03; task A04; branch `codex/native-a04-comparator`.
- Parent master: `013450a6d57ad766401660e6999fa92f99cceb42`; read-only native baseline: `6536691da6d5f6b3810454b05938f1968756df29`.
- Status: PASS_SCOPE for standalone synthetic test milestone; BLOCKED_REAL for G1/G2 and PREP_ONLY for shared adapter. Commit containing this handoff is the candidate for audit, not independently accepted.
- Ownership: only `native-combat/modules/comparator/**`. Central claims has no active claim for this scope; explicit user assignment used. No changes to master, engine, shared schemas/build or other workers. No PR, merge, force push or background jobs.

## Implemented

Strict V0.1 TSV/evidence parser; externally pinned freeze and run-receipt validation; byte hashes, patch/engine/seed consistency, PTS against actual raw media via ffprobe; conservative frame brackets; explicit bounded unordered groups with bijective matching; exact/interval label checks, missing/extra events, unknown/excluded coverage, first divergence and structured CLI. See README for proposal, arguments, semantics and limitations.

## Verification

Local Python 3.13.5, FFmpeg/ffprobe present; no third-party Python packages. `cd native-combat/modules/comparator && python3 -m unittest discover -s tests -v`.
- RED: 23 tests, 27 assertion failures (including subtests), exit 1 against a no-behavior stub. GREEN: 23 tests pass. Additional red checks demonstrated five failure cases (scenario comments, invalid initial HP, missing declared media, overlapping exclusions, scope beyond final frame). Final full suite: 27 passed, 0 failed, 0 skipped, 28.132 s, exit 0. Tests use hand-authored synthetic values, including V0.1 duel scenario SHA256 `c5792e74c6de4965537f99c3888d52814fc8795c7109aabd94f601f89ddba2aa`, 50000 milli damage and 40000/0 final HP; one-milli error fails. Actual FFmpeg generated 10-frame synthetic clip is independently probed, wrong PTS rejected; no real TFT video used.
- Repo rules and pinned source/tests/fixtures read via authenticated GitHub connector. Container `git ls-remote` failed DNS; no full checkout or baseline C++ test rerun, no Node/HUD/old sim suite (other workstreams unchanged). Local module files tested in isolation; publish via Git object API with parent tree and readback hash verification, not a local git push.
- Baseline source schema supported; no production adapter, no proof actual engine execution from receipt. No measured throughput. No real evidence: eligible/compared/mismatch not measured; synthetic only. All video files, generated logs, caches in temp/scratch.

## Audit risks / next work

A03/auditor must pre-pin freeze SHA and retain media/annotation provenance; A00 or independent runner must pin binary and capture stdout/receipt. Hashes check consistency, not authenticity or timing of annotation; a matching forged receipt cannot prove execution. Real source classification declared by caller; report never claims real fidelity. Scope/coverage sufficiency and frame-content accuracy require independent review. Grouped ordering supports consecutive unordered groups only; unknown and excluded fields not proof of correct engine behavior. A24 handles random effects/statistical validation; A04 does not choose seed, tune tolerances or fit. Request review of freeze/run schema, error coverage, and standalone tests before any A00/A03 integration. A03 to supply independently annotated real clip and pinned holdout. No credentials, videos, or holdout labels committed.
