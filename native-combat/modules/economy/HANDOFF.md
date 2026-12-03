# A16 handoff — D002-06-FALLBACK

- Date: 2026-12-03; branch requested: `codex/native-a16-economy`.
- Status: PREP_ONLY / candidate for Chief Auditor; not self-accepted.
- Base: master `013450a6d57ad766401660e6999fa92f99cceb42`; read-only baseline `6536691da6d5f6b3810454b05938f1968756df29`.
- Owner scope: `native-combat/modules/economy/**` only. No PR, merge, force push, shared contract or production wiring. Final published commit must be recorded in audit reply (a commit cannot embed its own SHA).

## Reference and transport

Direct Git HTTPS remains DNS-blocked (git ls-remote exit 128, Could not resolve host: github.com). Chief authorized connector fallback for A16. Read AGENTS.md and 9 docs/agents Markdown files at the pinned master, and all 11 native-combat baseline files. Connector base64 bytes were independently Git SHA-1 hashed against commit trees; the scratch reference was materialized, byte lengths and `git hash-object` checked for 21/21, and file/directory write bits removed. REFERENCE.tsv lists commit, blob SHA, size, path. Scratch reference is not a full checkout, not part of this implementation; no baseline source copied into candidate. Claims table has no active conflicting entry; ownership is explicit task assignment. Read-only design plan blob 2d9a2ed92df50eb24325fa1880d241caa9b3646d was consulted for A00 and boundaries.

## TDD and verification

Compiler GCC 14.2.0, CMake 3.31.6, AMD EPYC 9V74. Synthetic fixture and exact expectations in tests.cpp were written before implementation; same tests for RED and GREEN. No tolerance, label or seed changes.

- RED: `cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j2 && ctest --test-dir build --output-on-failure` with not-implemented stub. Build succeeded; CTest exit 8, 0 passed / 16 failed / 0 skipped, 0.03 s; expected failure from stub (`r.ok()`, `r.error==e`, `valid_state`).
- GREEN: identical command after implementation, 16 passed / 0 failed / 0 skipped, 0.04 s.
- Debug ASan+UBSan: `cmake -S . -B build-san -DCMAKE_BUILD_TYPE=Debug -DA16_SANITIZE=ON && cmake --build build-san -j2 && ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 ctest --test-dir build-san --output-on-failure`; 16 passed / 0 failed / 0 skipped, 0.64 s; no sanitizer diagnostics observed.
- Required 7 cases: interest 9/10/19/20/50 -> 0/1/1/2/5, augmented cap, insufficient gold atomic, combine 3 copies, sell declared gold, full bench, illegal XP. Extended 9 cases: XP progression, streak income, cascaded combine and item overflow, item legality, invalid config/state, unknown rules, arithmetic and ID overflow, board cap, fixed-seed 5000-action replay/conservation (`0xA1600011`). Checks remain active in Release; no asserts compiled out. Invalid action equality checks include all state fields; replay checks item ID set, copy count, expected gold deltas, equality of two independent state executions, invalid no-op and state validity. Test run is not a performance benchmark.

Input hash (SHA-256 tests.cpp, includes synthetic config and expected assertions): `4a696f4713c45be8a4e16d23282cdf721de287e78dabef09b7b237a38c3da79a`.
Implementation hashes SHA-256: economy.cpp `4a5ff5e0077db1ba9eac8206a861797e324b20033fd47d57164991a53a56f445`; economy.hpp `7ba7d55b658c5778d201a954439c2a2c34242a9bf1bd8912a64b6d0ded76be81`.

## Data and blockers

DATA_KIND synthetic; patch actual UNKNOWN, local fixture version synthetic-a16-v1; no external real game data or media. Real evidence: NOT_RUN (eligible 0, compared 0, mismatch N/A, unknown real behavior, first divergence N/A). No fidelity or strength claim. PERF NOT_RUN (no throughput claim). Contract a16-local-v1; synthetic config and ownership/atomicity assumptions in README. Dependencies: A05 rule pack, A00 shared adapter, A17 offer/pool transaction handshake, A18 round sequencing/passive XP, A19 observation/legal action exposure. No shared pool conservation or hidden-state noninterference claim beyond isolated local API.

Audit request: independently reproduce all tests at exact commit, inspect atomicity across cascade/sell/equip and overflow, review chosen tie-break and full bench behavior as hypotheses only; do not integrate without Chief approval and verified contracts. No background process running. No other branches edited by this workstream.
