# A19 observation prototype (mock v1)

Standalone C++20; no shared contracts, engine wiring or live-client access. This is a synthetic candidate, not verified TFT behavior.

## Build

From this directory:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j2
ctest --test-dir build --output-on-failure
cmake -S . -B build-sanitize -DCMAKE_BUILD_TYPE=Debug -DA19_SANITIZE=ON
cmake --build build-sanitize -j2
ASAN_OPTIONS=detect_leaks=1 UBSAN_OPTIONS=halt_on_error=1 ctest --test-dir build-sanitize --output-on-failure
```

CMake >=3.20 and a C++20 compiler; sanitizers require GCC/Clang. No third-party dependencies.

## Contracts and trust boundary

- `policy.hpp` / `a19_policy`: value-only `Observation` and `ActionMask`; legal mask takes observation alone. No global state, opponent shop/exact gold, true pool, seed, RNG or future matches in policy types.
- `mock.hpp` / `a19_projection`: trusted mock world and explicitly visible per-viewer `View`. `project` is pure; own state is copied, opponents projected by allowlist. Public episode ID, decision tick, rule config, visibility/scout availability must come from legitimate visible inputs, never hidden state. A tick must advance for every new decision/state snapshot. Previous observation must be trusted, for the same viewer and episode and strictly older. No pointers to world in output.
- `critic.hpp`: explicit training-only privileged copy; policy-only build links no projector or critic. This is API/type separation, not process isolation or a defense against malicious native code.

### Actual versus inferred

Own gold, HP, level, XP, shop, board, bench and items are exact mock observations. Opponent HP/level and complete scouted board/bench/items/traits are exact only at recorded `Timed.at`. Optional absent is unknown; timestamp older than `now` is stale; `can_scout` indicates current availability, not a fresh snapshot. Scout capture occurs only with both availability and explicit observation. History is carried by value. Own slot in opponent array is empty.

Opponent gold uses only explicitly enabled `normal_visible_interest` signal: [0,9], [10,19], [20,29], [30,39], [40,49], [50,+infinity). Last band has absent upper bound, not unknown gold. Unknown signal creates no new gold observation; previous observation remains stale. The mock adapter reads actual gold only to emulate that visible marker. Do not enable this profile in real integration without patch-specific UI evidence, including augments or alternate caps. No exact opponent gold is exported.

Pool is inferred: count current own board/bench and newly scouted holdings, converting stars to 1/3/9 copies (mock assumption). Ignore stale snapshots and shops. Subtract observed copies from optional public nominal count; if nominal unknown or observed exceeds nominal, estimate is absent. This is not a true remaining-pool count or a guaranteed bound under special copy rules. No RNG or true pool access.

## Legal mask (mock action subset)

Fixed 8 seats, 28 board cells, 9 bench slots, 5 shop slots, 8 synthetic champion IDs. Board indices 0..27, bench 28..36. Wait always allowed; scout other seats only if current availability, viewer alive and not finished. Planning allows affordable roll/XP (not at max level), toggle lock, buy affordable occupied shop slot if bench has free space, sell occupied own slot, move/swap occupied own slot to different slot subject to board capacity. Combat permits wait/scout only; finished/dead permits wait only. No auto-merge, free-roll, augment, consumable, item, carousel or special-action rules. These masks are conservative mock legality, not complete TFT legality. Rules are public configurable mock costs/cap/catalog. Negative visible quantities, invalid stars/IDs, incompatible history or invalid phase are rejected; hidden invalid data is not validated by policy projection. Fixed array sizes bound copy counts; gold uses signed 64-bit and 50+ path avoids overflow.

## Test scope

12 CTest cases, six mandated, including 256 fixed-seed hidden-state mutations and positive controls, absent-field checks, stale snapshot/availability, exact-zero vs unknown, maximum gold and tick, invalid inputs, pool isolation and policy-only compile/link. No raw memory serialization or timing-side-channel guarantee; future adapters and encoders must repeat noninterference checks. No real video, patch verification or policy strength evaluation.
