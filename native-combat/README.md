# Native combat engine (independent R&D)

Independent C++20 headless combat engine. All mechanics are candidate hypotheses, not verified Riot behavior. A00 Phase 1 separates the original V0.1 combat into static library `native_core` and a thin CLI; the mechanics and legacy file formats are preserved. The v1.0 contract is frozen on the implementation side for independent audit, NOT approved for production wiring. See [contracts/v1/README.md](contracts/v1/README.md), [integration/DEPENDENCIES.md](integration/DEPENDENCIES.md), and [HANDOFF.md](HANDOFF.md). No worker module is integrated, and no other workstream changed.

## Build and test

From native-combat/:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j2
python3 -m unittest discover -s tests -v
python3 integration/contract_hash.py --verify
# Optional independent wire-schema tests (declared dependencies):
# python3 -m pip install -r integration/requirements-schema.txt
python3 -m unittest discover -s integration/tests -p test_schemas.py -v
mkdir -p scratch
build/combat fixtures/synthetic-duel.tsv 1 30000 > scratch/duel-trace.tsv
python3 tools/compare.py scratch/duel-trace.tsv fixtures/synthetic-duel.evidence.json fixtures/synthetic-duel.tsv --allow-synthetic
build/combat fixtures/synthetic-7v7.tsv 42 30000 100000
```

Requires C++20, CMake >=3.20, Python >=3.11, FFmpeg/ffprobe. Native build and core tests use no third-party C++ dependencies. CLI: scenario TSV, seed, max simulated ms, run count. Single run emits TSV trace and JSON summary; multiple runs disable trace. Consumers link `native_core` and include `core/legacy.hpp` (`load`, `run`) for direct V0.1 usage. No v1 serializer or combat/lobby implementation yet: `contracts/v1/types.hpp` declares the versioned boundary and validators; `integration/registry.hpp` exposes a fail-closed adapter inventory. V0.1 has no patch metadata; do not relabel its trace as v1. Milli-HP units (100 HP = 100000), integer ms, basis-point crit probabilities. Candidate hex BFS targeting, fixed-point damage/armor/MR, shields, attacks, mana, single-target spells, seeded RNG. Equal-time events ordered by insertion, initial unit ID order; this is a known unverified bias. No full champion/trait/item/augment roster, AoE, mana lock, true damage, or projectile persistence yet.

## Reproduce compatibility

In a separate checkout/worktree at baseline `6536691da6d5f6b3810454b05938f1968756df29`, build native-combat with the same compiler/Release flags. Then run from the candidate's native-combat directory:

```sh
python3 integration/compatibility.py /path/to/baseline/build/combat build/combat --runs 100000
```

The script compares exact stdout traces, exit/error behavior, and stable summary fields (wall time excluded). It preserves the baseline's unresolved `draws` count. The v1 contract distinguishes timeout/draw/victory explicitly, but is not wired to legacy outcomes.

## Real video evidence (unchanged legacy tooling)

1. Obtain authorized clip with visible initial state and verified set/patch. Keep media outside Git, record source, rights, checksum. Do not access hidden game state.
2. Run `python3 tools/video_frames.py clip.mp4 scratch/clip-001` to extract every frame with original PTS, relative timestamps and video hash. Manually align combat zero.
3. Construct scenario from independently known stats; use synthetic evidence JSON as schema example. For real evidence set source.kind to video, include set, patch, url, rights, annotator, sha256, and scenario_sha256. Label each event with frame index, actor, target, kind, min_ms/max_ms and known numeric fields. Integers mean exact; [low,high] means uncertainty. Unknown fields omitted, never zero-filled. Separate calibration and holdout clips; freeze scope before running. Displayed damage is not necessarily HP loss (shield/overkill/rounding).
4. Generate trace then run `python3 tools/compare.py trace.tsv evidence.json scenario.tsv --video clip.mp4`. Comparator checks scope, ordered count/identity, timing, numeric labels and hashes; it does not authenticate annotation accuracy or trace generation. No fitting or automatic alignment. Each mismatch becomes a regression test.
5. Verify random effects with independent distributions rather than cherry-picking seed. Expand coverage from isolated attacks to spells, mana, movement, targeting, items, traits and full battles. Only then integrate with macro simulator and observation-masked self-play.

Acceptance: zero unexplained differences on independently annotated observable holdout, with coverage and uncertainties reported. Universal exact equivalence to proprietary engine cannot be proven from video. Synthetic tests do not count as real fidelity.

G0 synthetic compatibility: tested locally (see handoff). G1 real auto-attack: blocked, no eligible footage. G2 spells and movement, G3 item/trait interactions, G4 full combat, G5 simulator integration: not run on real data. No background process running.
