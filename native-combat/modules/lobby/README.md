# A18 - standalone lobby prototype

Status: PREP_ONLY; awaiting Chief audit. C++20, no external dependencies. Contract label `a18.mock.v1`; default patch label `synthetic-a18-v1`, not a Riot patch. All rule values and matching/ranking policies are candidate hypotheses, not video-validated TFT behavior.

## Run

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j2
ctest --test-dir build --output-on-failure
cmake -S . -B build-san -DCMAKE_BUILD_TYPE=Debug -DCMAKE_CXX_FLAGS='-fsanitize=address,undefined -fno-omit-frame-pointer -fno-pie' -DCMAKE_EXE_LINKER_FLAGS='-fsanitize=address,undefined -no-pie'
cmake --build build-san -j2
ASAN_OPTIONS=detect_leaks=1 UBSAN_OPTIONS=halt_on_error=1 ctest --test-dir build-san --output-on-failure
```

## Local contract

- Trusted host constructs `Lobby(Config, seed)` with exactly 8 fixed IDs 0..7. Config contains synthetic patch label, initial HP, survivor bound, recent window, odd policy, tie rule and finite per-round schedule. Each round has optional carousel/augment then planning, combat, resolution. `tick(delta)` advances positive integer ms up to the current boundary, never across multiple phases. `act(id, Action)` is only a once-per-player phase acknowledgement (not a shop, item, carousel or augment transaction). No readiness-dependent early advance.
- At combat entry, `state().matches` is the authoritative trusted schedule. Pairing is exact enumeration (at most 105 perfect matchings) minimizing lexicographically the number of recent real rematches and summed historical real encounters. Seed-derived round-local order breaks equal scores; order and side assignment are hypotheses. Recent history uses round numbers, including PvE rounds; history increments on scheduling, including timed-out matches. Odd subject minimizes prior extra assignments, then seeded order; ghost donor minimizes subject-to-donor encounters then donor count. Donor must be another alive real participant; one-sided ghost does not mutate donor or real matchup stats. Bye has no result and no damage/stats. No board snapshot storage; trusted host freezes donor board externally.
- Combat adapter takes a `Match` (round, per-round id, kind, A, optional B) and returns `CombatResult` with the identical match, explicit `Outcome`, optional winner survivor count, and elapsed integer ms. Win requires count in [1,max_survivors]; draw and timeout have no winner count; timeout must equal configured combat deadline. Unknown and invalid outcomes are rejected, never mapped to win or zero survivors. Baseline winner=-1 is ambiguous: do not map it to Draw or Timeout without separate end-reason evidence. The host must bind results to the correct lobby instance; IDs alone are not globally unique.
- `submit(batch)` accepts exactly one complete batch of non-bye results in any order during combat; validates identity, duplicate, status, bounds, then stages in canonical match order. HP/rank unchanged until combat deadline. At deadline with no staged batch, every scheduled non-bye match receives mock deadline Timeout. This is a scheduling fallback, not evidence that the native engine timed out. No automatic wins. Draw/timeout HP loss is configurable, default zero. Win damage to losing real participant = base_loss + per_survivor * winner_survivors. PvE and ghost record only A; PvP records both; bye records neither. Health is integer player HP, not combat milli-HP.
- All round damage is simultaneous. Clamp health at zero; rank new eliminations best-first by raw signed post-loss HP then prior HP (PostHpFirst) or prior HP then raw HP (PreHpFirst), lower player ID last tie-break. Assign unique ranks from the group's bottom-of-live-population slots. The sole positive-HP player receives rank 1 and champion ID. If all remaining players die simultaneously, rank 1 is a placement, champion remains unknown. If schedule ends with multiple alive, enter Exhausted, leave their ranks unknown. Finished and Exhausted are terminal; no timeout-as-win.
- `observe(id)` returns only public HP/rank, phase/round/remaining and that player's own acknowledgement. It does not expose schedule, seed, history, pending combat or opponent acknowledgement. `state()` and `submit()` are trusted-only; caller must authenticate observation ID and never expose trusted state to policy. This is a minimal projection, not A00/A19's observation contract. Rejected input uses `std::invalid_argument` with state unchanged. Tick uses copy-then-commit; submit validates before stage. Single-threaded; no concurrency guarantee.

## Integration boundaries

A00 frozen contract/adapter, A16 economy/shared pool and A17 board/action/macro hooks, native combat end reason/survivor count and immutable board snapshot are dependencies. No wiring, shared header or production code modified. A19 must own player authorization and masked observation adapter. Confirm patch-specific phase schedule, timeout/damage policy, tie/rank, ghost donor eligibility and recent matching algorithm with independent evidence before use. This mock omits health healing, shop/XP/economy, board persistence, ghost snapshots, real PvE/carousel/augment semantics and actual combat. No real evidence or game-strength claims.
