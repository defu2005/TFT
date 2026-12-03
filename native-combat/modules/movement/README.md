# A07 standalone movement candidate v0.1

Independent C++20 module, no shared contracts or engine integration. All mechanics are synthetic hypotheses. Public documentation describes a 4-row x 7-column player half (see https://wiki.leagueoflegends.com/en-us/Arenas_%28Teamfight_Tactics%29 and Set 18 reference https://cookpit.app/mechanic/positioning/). Patch 19.1 official notes (https://teamfighttactics.leagueoflegends.com/en-gb/news/game-updates/teamfight-tactics-patch-19-1/, 2026-12-01) discuss blocked paths and untargetable enemies but do not establish row parity, coordinate mapping, or path/target algorithms. Consulted 2026-12-03. The 7x8 full grid in tests is a candidate assembled from two halves; patch-specific orientation and special cells remain unverified. No media copied. No patch declared verified.

## API and invariants (local mock, not A00 contract)

`Grid(width,height,odd_rows_shift_right)` accepts each dimension 1..16; zero-based offset col,row; odd=true means odd rows shifted right, otherwise even rows. Distance is axial hex distance; neighbors precomputed in ascending row-major index. `Board` owns mock units with nonnegative int IDs, teams 0/1, range 1..32, unique live positions. Dead units may share positions but never occupy cells. Use one Board per combat and one serialized caller; not thread-safe.

`plan(id,previous,policy)` is pure. Returns attack if target within range, move with next cell, wait if no path, no_target if dead/no eligible enemy, moving if reserved. Alive targetable enemies only; untargetable units still block cells. Previous target retained only with retain=true and still eligible; caller carries previous target. Otherwise choose nearest by hex distance; tie by low ID or low row-major cell index. BFS shortest path to any free cell within attack range, ignoring future changes, traverses neighbors ascending or descending. Does not fall back to more distant enemies if chosen target blocked. Moving target uses last committed position. No LOS, special targeting, taunt, jumps, displacement, dynamic range, attack or actual damage logic.

`begin(id,to,now,duration)` reserves free adjacent destination while retaining occupied origin; returns board-local ticket with due time and serial. `finish(ticket,now)` commits exactly that pending ticket at or after due, rejects stale, early, duplicate, or nonmatching tickets within same Board (not an authentication token). `kill` cancels pending ticket and releases both cells. `set_targetable` changes eligibility without freeing occupancy. Invalid coordinate, ID, attributes, negative/overflow time or time before last successful mutation throws invalid_argument. Rejected legal-domain operations return false/empty, no state or clock mutation. Time is supplied by caller in integer ms; equal-time calls resolve in caller order, finish may arrive late. No global scheduler, move speed formula, cross-board ticket identity, or simultaneous swap. A00/A08 must define ordering before integration; avoid replaying a ticket into another Board. Caller retains target across moves and is responsible for combat scheduling.

`trace()` returns accepted state changes TSV (ms, kind, actor, from col,row, to col,row); cancel and death are separate events. `decision_line()` formats a pure decision (ms, kind, actor, target or -, step or -); not a shared trace schema. Rejected actions and plan queries do not modify state trace. Deterministic given same input and call order, no RNG. No throughput claims: string trace always enabled, full combat not implemented.

## Hypothesis matrix and video experiments (not run)

| Variable | Candidate modes | Controlled observation needed |
|---|---|---|
| Shape/orientation | width,height, odd/even offset | Full board before combat and rotated/mirrored match; map both teams' hex centers and verify parity |
| Target tie | low ID / low row-major index | Equal-distance enemies, swap positions, repeated runs; internal ID not visible, do not infer from labels |
| Aggro | nearest every decision / retain eligible previous | Target alive while second enemy becomes nearer; death or untargetability forces eligibility check |
| Path | BFS ascending / descending neighbor order | Equal-length routes around static blocker; compare first destination and later choices, not unseen internal path |
| Reservation | retain origin + reserve destination until arrival; no swap | Two units contest same cell, adjacent opposing movements, source death mid-move |
| Timing | caller duration, arrival >= due; serial ties | Original video PTS, visible start/arrival intervals; distinguish animation from logical occupancy, uncertain simultaneous order |

Use authorized clips on pinned patch, independently observed initial board and visible range, freeze scope/labels before prediction; original video hash and PTS; unknown/occluded positions and target not treated as zero. Use separate calibration/holdout. Compare only eligible visible decisions/intervals, record contradictions; do not tune on holdout or choose seed after result. A03/A04 own evidence and comparison. Zero real clips/labels, no G2 acceptance.

## Reproduction

```sh
cd native-combat/modules/movement
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j2
ctest --test-dir build --output-on-failure
cmake -S . -B build-san -DCMAKE_BUILD_TYPE=Debug -DCMAKE_CXX_FLAGS='-fsanitize=address,undefined -fno-omit-frame-pointer -fno-pie' -DCMAKE_EXE_LINKER_FLAGS='-no-pie'
cmake --build build-san -j2
ctest --test-dir build-san --output-on-failure
cmake -S . -B build-clang -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=clang++
cmake --build build-clang -j2
ctest --test-dir build-clang --output-on-failure
```

Standard library only. CMake 3.20+, GCC or Clang with C++20. See HANDOFF for actual results. No existing root build or legacy code modified.
