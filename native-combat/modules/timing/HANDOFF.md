# Handoff A09 - mana / cadence / cast / projectiles

- Branch: codex/native-a09-timing; base master: 013450a6d57ad766401660e6999fa92f99cceb42.
- Native read-only reference: 6536691da6d5f6b3810454b05938f1968756df29.
- Date: 2026-12-03. Agent: A09. Scope: PASS_SCOPE candidate standalone, pending independent audit; G2 real validation and production wiring blocked.
- HEAD: use git log -1 --format=%H on this branch. All changes restricted to native-combat/modules/timing/.

## Verification

- Local DNS prevented Git clone/fetch. Read master rules, claims (not edited), design and baseline via GitHub connector. Isolated local module-only git workspace, not a full checkout; remote commit created from exact master tree. Full master and integrated native engine tests not rerun; no changes to either.
- RED: 15 independent tests written first with linkable stub, CTest exit 8, 0/15 pass, 15 fail (missing transitions, missing validation). GREEN: all 15 pass. Four additional characterization tests for existing boundary/trace behavior pass, 19 total. No disabled/skipped cases.
- Release GCC 14.2.0, CMake 3.31.6, x86_64: 19/19 pass, 0 failures, 0 skipped, 0.09 s on CTest suite. Clang 17 ASan+UBSan debug: 19/19 pass, 0 failures/skips, 0.45 s, no diagnostics. See reproduction below. Times are test process wall-clock, not simulator throughput.
- Inputs: synthetic hand-derived cases in tests/timing_tests.cpp, SHA256 9459fe1fdb16eaccdb94fe3c6646e1a07913dc540592e7f348e36d9466ff7fa2. No real patch, footage, labels or holdout accessed. Seed not applicable (no RNG). Real eligible/compared 0/0; mismatch, unknown, excluded counts N/A (no dataset); no first divergence measured. No combat benchmark performed.
- Self-review only, no fresh-context reviewer available. Independent review requested from original audit chat. No production integration/merge.

## Reproduction (from repo root)

```sh
cd native-combat/modules/timing
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j2 && ctest --test-dir build --output-on-failure
CXX=clang++ cmake -S . -B build-sanitize -DCMAKE_BUILD_TYPE=Debug '-DCMAKE_CXX_FLAGS=-fsanitize=address,undefined -fno-omit-frame-pointer'
cmake --build build-sanitize -j2
ASAN_OPTIONS=detect_leaks=1 UBSAN_OPTIONS=halt_on_error=1 ctest --test-dir build-sanitize --output-on-failure
```

## Open decisions / dependencies

Local timing v0.1, not frozen shared contract. All modes and fixed-target restrictions documented in README. A00/A08 must provide production causal event scheduling adapter and global IDs; no shared files changed. A05 pins actual patch data; A01/A03 provide authorized and independently annotated video; A04 compares; A24 calibrates on non-holdout. Real gate blocked until those inputs. No mana-from-damage formula, CC duration, re-targeting, actual champion spells, animation predictions or damage logic. Trace always enabled; throughput not measured. Exact mechanics and timing unknown. No background process, no PR, no merge, no other branch edited.
