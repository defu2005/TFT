# A07 handoff - movement candidate

Date 2026-12-03; branch codex/native-a07-movement; parent 013450a6d57ad766401660e6999fa92f99cceb42; read-only native baseline 6536691da6d5f6b3810454b05938f1968756df29; plan 53b3dc150aeecffa8767b5c228c5ff8bc6b0012d. Scope native-combat/modules/movement/ only. Status candidate standalone, pending independent audit; no self-acceptance or merge. No shared contract changes. Local isolated directory (not full git checkout); Git HTTPS failed DNS, connector used for remote reads/commit. Final remote SHA is reported separately to avoid a self-referential hash.

Implemented: offset hex geometry, neighbors/distances, BFS with explicit tie policies, target/aggro retention and retarget on death or untargetability, occupancy/reservation and timed arrival with board-local tickets, deterministic state and decision TSV, malformed input and time overflow guards. See README for assumptions and planned video experiments.

TDD: initial 12 tests compiled against nonfunctional stubs and all failed assertions (CTest exit 8), then 12 passed. Added decision trace test, observed RED against empty formatter, then GREEN. Added reservation path regression: first 4x2 board had no detour (diagnostic returned wait); 4x3 fixture permits detour and regression passed against existing implementation. No test acceptance relaxed for real data. Final commands in README:

| Configuration | Passed | Failed | Skipped | CTest wall time |
|---|---:|---:|---:|---:|
| GCC 14.2 Release | 14 | 0 | 0 | 0.03 s |
| GCC 14.2 Debug ASan+UBSan, no PIE | 14 | 0 | 0 | 0.12 s |
| Clang Release | 14 | 0 | 0 | 0.03 s |

All 7 required cases present. CMake 3.31.6, Linux. No sanitizer diagnostics. Inputs: literal synthetic scenarios in tests/test.cpp, no external data or RNG; git blob hash verifies exact tested source. No real clip (eligible/compared/mismatch = 0/0/0; unknown/excluded not measured; no first divergence). No patch-fidelity claim. No perf benchmark: test runtimes are not combat throughput. Full master Node/Python suite not run (not materialized, no root changes), baseline read only. Standalone library does not implement complete fights.

Dependencies: A00 and A08 freeze scheduler/contract before adapter/integration; A05/A01/A03 supply patch/geometry and authorized clip labels. Need independent verification of full 7x8 board geometry, row parity, target tie/retention, path selection and movement duration/reservation timing. Same-time ordering and late completion policy are candidate assumptions. A07 does not own shared scheduler or contracts. Self-review only, request independent auditor to inspect code, rerun Release and sanitizer, then choose scope; G2 blocked by real evidence. No background jobs. No other branches modified.
