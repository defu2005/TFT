# Handoff: A08 event queue / RNG / ordering / determinism

Date: 2026-12-03. Agent: ChatGPT A08. Status: PASS_SCOPE (standalone synthetic candidate only; pending independent audit). Branch `codex/native-a08-scheduler`, parent `013450a6d57ad766401660e6999fa92f99cceb42` (remote master at start). Native reference `6536691da6d5f6b3810454b05938f1968756df29`, read-only. Ownership: `native-combat/modules/scheduler/**` only. Master claims table read, not edited. No shared header/build edits, no PR or merge. No background processes.

## Implemented

Header-only C++20 event heap, three equal-time order modes, monotone time/phase, cancellation generations, inclusive deadline and cumulative budget (including stale events), zero-delay loop test, fixed-width deterministic SplitMix64 and four isolated named streams, rejection sampling, candidate lethal/tie/projectile policies, explicit outcome status, canonical ASCII event TSV. See README for limitations, caller responsibilities and reproduction commands.

## Fresh verification

Linux x86_64, Intel Xeon Platinum 8573C, GCC 14.2.0, Clang 17.0.0, CMake 3.31.6. Synthetic only (no patch, no game data, no real-video evidence; all real counts zero; no empirical accuracy). Test-first RED: 10/10 failed with behavior assertions against a temporary interface-only placeholder; not committed. GREEN: 10/10 passed. Added named bounded RNG assertion (independent Python known-answer calculation seed 42, first crit bound 7 = 2): RED failed, GREEN passed. Corrected an erroneous large-bound test literal using independent Python calculation before final verification (not fitted to engine/video). Strengthened reverse-phase and serialized-trace tests. All test functions use active runtime checks, not assert compiled away in Release.

| Configuration | Command (see README for exact configure flags) | Pass/fail/skip | CTest wall time |
|---|---|---|---|
| GCC Release | cmake build + ctest --test-dir build --output-on-failure | 10/0/0 | 0.08 s |
| Clang Release | cmake build + ctest --test-dir build-clang --output-on-failure | 10/0/0 | 0.06 s |
| Clang Debug ASan+UBSan | cmake build + ctest --test-dir build-san --output-on-failure | 10/0/0 | 0.48 s |

All seven required cases present, plus invalid input, serialization and stress. Stress: 50,000 events, seed 123, independent sorted tuple oracle; 50,000 popped, 0 stale, 0 budget/timeout, drained. Synthetic serialized 128-event trace seed 20261203 (plus test PASS marker) compared byte-for-byte across all three builds; SHA256 `1fc544702b003a1fb5f2a90e13a66853d93bc92546e9368f655b417e09943964`. No full-combat throughput benchmark; test timings not representative of real fights. MSVC/other architectures untested. Root/master suites and native baseline tests not rerun: container GitHub DNS failed; standalone module has no root dependencies and does not change existing code. Connector used for pinned remote reads and branch delivery; local Git is a verification workspace, not upstream checkout. Verify remote blob hashes against local tested files and compare with base.

## Dependencies / risks / audit request

A00 contract/adapters not frozen for this worker; no production integration. A09 owns timing, A06 owns damage, A03/A04/A24 own independent evidence/comparison/calibration. Real TFT timing/order/projectile/tie/RNG hypotheses not established; no video or authorized labeled starting state used. Token slots queue-local; single cancellation token; no allocation cap, checkpoint restore, threaded API, complete combat pipeline or statistical claim about Riot. Auditor should independently rebuild pinned branch, rerun 10 tests and compare trace bytes; A00 should preserve V0.1 adapter behavior separately, map candidate modes explicitly, add queue lifecycle/phase contracts and avoid treating timeout/stall/budget as a win. G1-G5 not run. No request for external data needed to complete standalone candidate; real validation depends on A01/A03.
