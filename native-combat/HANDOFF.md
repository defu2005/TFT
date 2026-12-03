# Handoff: A00 core architecture & integration, Phase 1

- Branch: `codex/native-combat-engine`. Base: `6536691da6d5f6b3810454b05938f1968756df29`; master read-only `013450a6d57ad766401660e6999fa92f99cceb42`; design `53b3dc150aeecffa8767b5c228c5ff8bc6b0012d`.
- Agent: A00 / ChatGPT. Date 2026-12-03. Status: **PASS_SCOPE for local Phase 1 implementation and synthetic compatibility, pending independent auditor acceptance**. The enclosing commit is the candidate; no self-referential HEAD hash here. Phase 2 not started. No production merge, PR, worker integration, claims edit, media commit or background job.
- Frozen v1.0 contract bundle SHA-256: `aea5530d5b12c05c394cf5eea4892753c2f5a52865f0c7347e7f56d0b2000d4a`. Verify via `python3 integration/contract_hash.py --verify`. The freeze is a candidate for the original auditor, not approval to wire modules.

## Implemented scope

`native_core` static C++20 library: `core/legacy.hpp`, `core/legacy.cpp`, `core/scenario.cpp`. Thin CLI `src/main.cpp`; same V0.1 validated 21-column scenario and 13-column trace, same summary fields and simulation algorithm. `contracts/v1/` typed interfaces and five offline Draft 2020-12 JSON schemas, hash and wire docs. `core/contracts.cpp` validates version, representation bounds, cross-field damage accounting, scenario uniqueness, result status, observation shape/timestamps and lobby pool conservation. `integration/registry.*` fail-closed inventory; `legacy.v01` only usable through legacy API; all v1 adapters pending. `integration/DEPENDENCIES.md` maps all A00-A24 dependencies and acceptance gates; `integration/compatibility.py` reproduces old/new differential. Original 15 tests preserved byte-for-byte inside test_native.py; appended 11 API/contract tests plus 14 separate wire-schema tests. Fixtures and legacy Python tools untouched. No v1 JSON serializer/parser, real combat adapter, lobby engine, observation projection, worker code, learned model or real mechanic verification yet. JSON shape checks do not establish hash authenticity, all cross-record semantics or hidden-state noninterference; adapters must implement those checks before approval.

## Verification (fresh local results, all synthetic)

Network DNS from compiler container blocked direct Git clone. Used isolated native-combat snapshot reconstructed from connector and verified exact Git blob SHA for all nine baseline build/test/fixture files. Connector remote commit/lease used for publication. Not a full repository checkout; unrelated workstreams not built/tested. Baseline original 15 tests passed before changes. Initial 9 new tests failed on baseline (missing library/contract executable); two additional behavioral checks for invalid ID and missing damage event payload failed on initial implementation before fixes. Wire-schema test failed while schema absent; hash test failed before verifier. All subsequently passed. This is author self-review (no subagent/reviewer tool); independent acceptance belongs to original chat.

| Verification | Command / result |
|---|---|
| GCC 14.2 Release | `cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j2 && python3 -m unittest discover -s tests -v`: 26 passed, 0 failed/skip |
| Clang 17 Release | Same configure/build with `-DCMAKE_CXX_COMPILER=clang++` into a separate build directory; set `TFT_COMBAT_BIN` to its combat binary; 26 passed, 0 failed/skip |
| Clang 17 Debug ASan+UBSan | `-fsanitize=address,undefined -fno-omit-frame-pointer`; full 26-test suite, 1,000 synthetic 7v7 runs; exit 0, no sanitizer diagnostics; ASAN_OPTIONS=detect_leaks=1 UBSAN_OPTIONS=halt_on_error=1 |
| Wire schema | `python3 -m unittest discover -s integration/tests -p test_schemas.py -v`: 14 passed, 0 failed/skip, jsonschema 4.26.0 and referencing 0.37.0 (requirements file provided) |
| Freeze | `python3 integration/contract_hash.py --verify`: matches; tampering test rejects changed types.hpp |
| Differential GCC/GCC | `python3 integration/compatibility.py BASELINE_BINARY build/combat --runs 100000`: 52/52 cases match exactly (42 single-run cases across 2 fixtures, 7 seeds, 3 limits; 9 invalid inputs/CLI errors; 1 batch). Exact stdout, exit/error messages, stable summary fields; wall timing excluded. |
| Differential GCC/Clang | Same script with Clang candidate and `--runs 10000`: 52/52, identical trace/summary digest across compilers for sampled scenarios. |

Environment: Intel Xeon Platinum 8573C, 5 visible logical CPUs, single-thread run; GCC 14.2.0, Clang 17.0.0, CMake 3.31.6, Python 3.13.5, FFmpeg 7.1.5. 100,000 synthetic 7v7 runs, seed 42 onward, 30,000 ms limit: both baseline and candidate report 44,933,630 events, digest `4949411515823176025`, team0 9,362/team1 5,153 wins, 85,485 unresolved draws/timeouts; completed victories 14,515. Baseline 3.54718 s / 28,191.4 runs/s, candidate 3.98498 s / 25,094.2 runs/s (one observed GCC Release run each; candidate about 11% lower throughput; noisy shared environment, not an optimization claim). A23 should independently profile meaningful completed fights. Cross-compiler 10k run matched 4,492,731 events and digest `15959093281698713507`; do not compare speed across compilers as an isolated refactor effect. Sanitizer 1,000: 449,507 events, 856 unresolved, 90/54 wins, digest `13689898557833615521`.

Input SHA-256 (baseline fixtures, unchanged):
- synthetic-duel.tsv `c5792e74c6de4965537f99c3888d52814fc8795c7109aabd94f601f89ddba2aa`
- synthetic-7v7.tsv `c6ced317444f56ae0551cfc5e4f57b21d80599bb18ee8c695b36bd7430ceb976`
- synthetic-duel.evidence.json `93e5750a5050b1422e107f6a1c86d7764b4dbf6d13565a275a5fd50cbc33ba92`

Data: repository synthetic fixtures and generated synthetic video test only; no external real video, set/patch not established. Real eligible=0, compared=0, mismatch/unknown/excluded N/A, no first divergence. G1-G5 remain BLOCKED/not run; do not read synthetic compatibility as real accuracy.

## Decisions / risks / next steps

- Ruling: preserve every V0.1 mechanic including single RNG stream, insertion/ID tie bias, simplified spells and legacy unresolved draw counter; contract distinguishes outcome in v1 but no unsafe semantic conversion. Changing this now would defeat the compatibility objective. A06-A10/A23 will research fixes on owned scopes.
- Ruling: v1 wire schema and C++ typed API share explicit integer units, required nullable fields, decimal uint64 seed/observation ID, patch/config/input/contract hashes and detached JSONL trace hash. JSON parser/serializer and named RNG derivation are adapter dependencies, not implemented here. Patch field value types are intentionally envelope-level until A05 provides accepted category definitions. Runtime validation checks bounds/relations, not full game semantics, hash authenticity or policy projection. Any incompatible contract change requires version/hash and audit.
- Ruling: code stays in A00-owned native-combat paths; worker modules never auto-discovered by CMake. All v1 registry entries fail closed until audit-approved wiring. Own exact state vs opponent observed intervals/snapshots documented; A19 must prove noninterference, including IDs and masks; no live client integration.
- Ruling: isolated connector snapshot instead of git worktree because direct network unavailable; compare exact blob SHAs and remote diff. No independent reviewer tool, self-review only. Auditor should rerun clean checkout at candidate SHA.
- Deferred minor: long single-definition JSON schema lines and compact legacy formatting; no behavior change for this refactor. Benchmark variation/performance and unresolved outcomes go to A23.
- Audit request: approve only Phase 1 code + v1 contract scope after independent checks; do not authorize worker integration until each accepted SHA and explicit user permission. Once approved, A00 adapts accepted workers in dependency order; reject unsupported mechanics and report failures to owner. No other branch edited, no background process.
