# Native combat engine (independent R&D)

Independent C++20 headless combat engine. All mechanics are candidate hypotheses, not verified Riot behavior. See HANDOFF.md for measured local results and blockers. No existing workstreams changed.

## Build and test

From native-combat/:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
python3 -m unittest discover -s tests -v
mkdir -p scratch
build/combat fixtures/synthetic-duel.tsv 1 30000 > scratch/duel-trace.tsv
python3 tools/compare.py scratch/duel-trace.tsv fixtures/synthetic-duel.evidence.json fixtures/synthetic-duel.tsv --allow-synthetic
build/combat fixtures/synthetic-7v7.tsv 42 30000 100000
```

Requires C++20, CMake >=3.20, Python >=3.11, FFmpeg/ffprobe. CLI: scenario TSV, seed, max simulated ms, run count. Single run emits TSV trace and JSON summary; multiple runs disable trace. Milli-HP units (100 HP = 100000), integer ms, basis-point crit probabilities. Candidate hex BFS targeting, fixed-point damage/armor/MR, shields, attacks, mana, single-target spells, seeded RNG. Equal-time events ordered by insertion, initial unit ID order; this is a known unverified bias. No full champion/trait/item/augment roster, AoE, mana lock, true damage, or projectile persistence yet.

## Real video evidence

1. Obtain authorized clip with visible initial state and verified set/patch. Keep media outside Git, record source, rights, checksum. Do not access hidden game state.
2. Run `python3 tools/video_frames.py clip.mp4 scratch/clip-001` to extract every frame with original PTS, relative timestamps and video hash. Manually align combat zero.
3. Construct scenario from independently known stats; use synthetic evidence JSON as schema example. For real evidence set source.kind to video, include set, patch, url, rights, annotator, sha256, and scenario_sha256. Label each event with frame index, actor, target, kind, min_ms/max_ms and known numeric fields. Integers mean exact; [low,high] means uncertainty. Unknown fields omitted, never zero-filled. Separate calibration and holdout clips; freeze scope before running. Displayed damage is not necessarily HP loss (shield/overkill/rounding).
4. Generate trace then run `python3 tools/compare.py trace.tsv evidence.json scenario.tsv --video clip.mp4`. Comparator checks scope, ordered count/identity, timing, numeric labels and hashes; it does not authenticate annotation accuracy or trace generation. No fitting or automatic alignment. Each mismatch becomes a regression test.
5. Verify random effects with independent distributions rather than cherry-picking seed. Expand coverage from isolated attacks to spells, mana, movement, targeting, items, traits and full battles. Only then integrate with macro simulator and observation-masked self-play.

Acceptance: zero unexplained differences on independently annotated observable holdout, with coverage and uncertainties reported. Universal exact equivalence to proprietary engine cannot be proven from video. Synthetic tests do not count as real fidelity.

G0 synthetic tests: passed locally. G1 real auto-attack: blocked, no eligible footage. G2 spells and movement, G3 item/trait interactions, G4 full combat, G5 simulator integration: not run on real data. No background process running.
