# A10 - Candidate effect lifecycle (C++20)

Standalone header-only library `tft_effects`, local contract `a10.effects.v0.1`. No dependency on unmerged modules or shared headers. No external data, game client, patch parameters or verified Riot mechanics. All semantics below are candidate choices, not claims about TFT.

## Build

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j2
ctest --test-dir build --output-on-failure
```

CMake >=3.20, C++20 compiler. No third-party libraries. The tests use runtime checks even in Release (not disabled by NDEBUG).

## Local API and integration proposal

`include/effects.hpp`, namespace `tft::effects`. `Engine` owns only effects and a bounded roster of live IDs. IDs are uint32 (including 0), time is signed int64 milliseconds, numeric amounts are signed int64 milli-units; stat bases and flat modifiers must share caller-defined units. Basis points use 10000 = 100%. A00 owns canonical contracts; this is not a replacement for them.

```cpp
using namespace tft::effects;
Engine effects({1, 2});
Budget budget(1000);
Spec s;
s.cap = 3;
s.mod = Modifier{Stat::ad, 20000, 0};
effects.apply({2, 1, 7}, s, 5000, Mode::stack);
auto ad = effects.modified(2, Stat::ad, 100000); // 120000, synthetic
// Schedule next_due() in A08. Advance, then resolve returned intents via A06.
auto intents = effects.advance(5000, budget);
```

| Operation | Candidate behavior |
|---|---|
| Key | `(target, source, effect ID)`, ordered lexicographically; same ID from different sources is independent |
| Lifetime | Applied at current clock, positive finite duration, expires at `now+duration`; default interval `[start,end)` |
| Stack | Add one up to cap (including at cap refresh expiry), preserve periodic phase; one shared lifetime, not independent per-stack expiry |
| Refresh | Keep count and periodic phase; set expiry to `now+duration` (may shorten); require identical definition |
| Replace | Overwrite definition, reset stack count to 1 and periodic phase; works for absent keys too |
| Modifiers | AD/AP/armor/MR/attack speed; flat amounts and additive bps summed per stat, scaled by stack count; selectable flat-then-percent or percent-then-flat; clamp aggregate multiplier to >=0, signed division truncates toward zero, no implicit stat-specific clamp |
| CC | Stun/silence/root/disarm flags only; adapter decides restrictions on movement/cast/attack |
| Immunity | Block a new application containing matching CC (entire composite effect); existing CC suppressed while immune by default, resumes if still active; alternate block-only policy. Immunity is not cleanse; other components of an existing CC effect remain active |
| Periodic | First tick after one period, no tick on apply. Owner-targeted numerical intent, amount times stacks. Default no tick at expiry; configurable include-last-tick policy; expiry removed before external dispatch at same timestamp |
| Trigger | Match hit/cast/death and owner role (actor/target); recipient owner/event actor/event target; numerical action amount times stacks. `emit` is a synthetic internal event only, FIFO, actor=effect source, target=selected recipient; emits once per trigger, not per stack |
| Order | Ticks ordered by time then configurable ascending/descending key; triggers ordered by same key policy within each event. Actual cross-module same-timestamp order belongs to A08 |
| Cleanup | `erase(key)` removes one active instance. `remove_unit(id)` removes all effects with matching source or target; ID cannot be reused. Death notification must occur before removal. No resurrection/summon API in this prototype |
| Hooks | `Intent{time,key,source,recipient,kind,amount}` for damage/heal/shield. A06 resolves HP, mitigation, shield consumption, overheal/overkill and emits authoritative events; no HP state or double application here |

A00/A08 adapter: drive `next_due()` one boundary at a time, call `advance(t,budget)` before resolving external events at time t under the candidate expiry policy. Resolve returned numerical intents before advancing past their timestamps; a bulk jump returns past intents against a staged snapshot and is only safe when no intermediate action changes effects. Use `modified`, `has_status`, `is_immune` and `erase` at current clock. Forward authoritative hit/cast/death events to `dispatch`; for death use actor=dying unit and target=killer (both registered until cleanup; for no killer use explicit self-target in the local adapter only if approved). Dispatch returns intents and does not itself mutate effects or health. Internal `emit` is for synthetic trigger-chain modeling; do not map it to a real kill/hit without validation. Share a single budget through all downstream causal events and hooks, never reset it during a chain. On budget error abort/truncate the combat as an error, never record a win. A08 owns global ordering and cross-module cancellation; A00 must freeze adapter conventions first.

## Bounds and failure modes

1-256 unique registered units; 1-4096 active keys; 1-64 stacks per effect; absolute flat modifier <=1e9, individual bps in [-10000,10000], numeric actions in [1,1e9]. Budget constructor 1-100000 units of work; each periodic tick consumes one, each dispatch event (root/internal) and matched trigger consumes one. FIFO without call-stack recursion. Invalid IDs/enums, empty definitions, invalid amounts/durations, incompatible refresh, nonmonotonic time and overflow throw explicit exceptions. Capacity and budget exhaustion throw `length_error`; overflow throws `overflow_error`. Advance stages changes and returns no partial intents on failure; clock/effects unchanged, work budget consumed. Dispatch is read-only and returns no partial result on failure. `stacks(key)==0` means instance absent in this known local state, not an inference about unobserved game data. Optional absent fields mean explicitly no component; an adapter must reject unknown required fields rather than substitute defaults.

## Interaction inventory / real evidence plan

All listed primitives are implemented candidates; real evidence status for every row is NOT_RUN. Freeze patch, initial state, video hashes, visible scope and tolerance independently before experiments. Separate calibration and holdout.

| Interaction | Proposed distinguishing observation | Owner dependency |
|---|---|---|
| Expiry vs tick | Damage/heal popup at final tick, compare last-tick include/exclude using PTS intervals | A01/A03/A08 |
| Stack vs refresh vs replace | Repeat an isolated effect with known cap; observe stat/damage changes and expiration | A05/A06 |
| Source death / target death | Observe whether aura, DOT or shield persists after source death | A03/A06/A08 |
| Additive vs multiplicative modifiers | Independently establish baseline and isolated modifiers, then combination; compare before/after damage and rounding | A05/A06/A24 |
| CC and immunity | Isolated stun then immunity, inverse order, overlap, expiry; count interrupted actions and uncertainty | A07/A09 |
| Periodic healing and shielding | Separate visible heal amount, shield bar, actual HP delta and overkill; no inference from obscured bar | A02/A06 |
| Hit/cast/death trigger ordering | Single trigger, combinations and lethal ties, then distinguish order only when visible timestamps permit | A08/A09/A11 |

Not implemented: real patch data, champion/item/trait definitions, arbitrary expressions/conditions, per-stack lifetime, aura propagation, cooldown/proc probability, source persistence modes, summons/resurrection, stat-specific clamp, full cross-module scheduling. Unsupported content must be flagged, not silently approximated. Current map scans and transactional copy in `advance` favor correctness; no throughput claim or benchmark yet. Optimize only after A23 representative profiling and independent fidelity tests.
