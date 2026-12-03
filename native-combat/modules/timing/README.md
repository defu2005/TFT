# A09 timing candidate v0.1 (standalone)

C++20 library `timing`, namespace `tft::a09`. No external dependencies beyond CMake >=3.20 and a C++20 compiler. Read the baseline at `6536691da6d5f6b3810454b05938f1968756df29` (native-combat/src/main.cpp, README, HANDOFF, synthetic tests). This module does not modify it. **All mechanics and durations are hypotheses; no real TFT timing is verified.** Patch unassigned. No hidden state or live integration.

## Build

From this module directory:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j2
ctest --test-dir build --output-on-failure
```

## Local interface (not the A00 shared contract)

One machine controls one source and one fixed target. Caller constructs an explicit Config (all durations in integer ms, all mana in integer milli-units, plus mode selectors and nonempty provenance), then calls `advance`, `receive_mana`, `set_period`, `interrupt`, `kill_source`, `kill_target`. The caller is responsible for validating the completeness and provenance of real patch data before construction; zero is a valid explicit value for some fields, never an unknown marker. The module checks ranges and mode validity but cannot authenticate the provenance string. All commands are chronological; due internal events at time t are processed before an external command at t; equal-time internal events are ordered by insertion. This is a local candidate ordering, not Riot's or A08's policy. Invalid numeric/config inputs throw invalid_argument before advancing time. The local horizon and duration bounds are 600000 ms, not game rules. There is no RNG: identical chronological inputs give identical traces. Action IDs are local and stable, not global IDs.

## Candidate behavior

- Ready at t=0, then attack start -> windup -> attack launch -> impact. Travel=0 models a melee/instant hit; positive travel is explicitly supplied for ranged. Multiple projectiles may be airborne. Attack starts repeat at the configured period measured from attack start, not hit. Windup must be strictly shorter than period. No visual animation duration is inferred; displayed frame times are independent observations, not aliases for these internal milestones.
- At ready, a cast starts instead if enabled and mana reaches positive cap and lock has expired. It spends all mana, schedules a spell hit at cast_delay, then next ready at spell completion plus current period. The mana lock covers the cast and the explicitly configured post-cast duration, end-exclusive. Incoming mana is an explicit amount supplied by caller (not a damage-to-mana formula); overflow-safe saturation. Cast does not spontaneously start on receiving mana. Attack gain mode is on_launch or on_hit, never both. No grant to dead source on persistent impact. On-launch gain can precede a later canceled impact. Zero gain is recorded as such. Cap 0 with cast disabled is permitted.
- Speed mode snapshot_cycle preserves already scheduled ready and windup deadlines. rescale_cooldown sets next ready to now + ceil(remaining * new_period / old_period), clamped not before unfinished windup; current windup remains fixed. A cast already underway keeps its completion time; its recovery uses the current period at completion. Period is an explicit input, not calculated from attack-speed stats. All durations have provenance, not default champion values.
- Interrupt during windup/cast cancels that active action and stale deadline via action/ready tokens; next ready is interrupt time + current period. No mana refund; interrupted cast retains the original planned lock endpoint. Interrupt while idle does not cancel already launched projectiles. CC duration/immunity are not modeled. Death of source cancels unfinished windup/cast, prevents new actions; airborne mode cancels or persists at scheduled impact, with no mana credited to dead source. Dead target suppresses launch/hit/spell; in-flight projectile never retargets. If both dead, target cancellation takes precedence. No resurrection, summons, movement, damage resolution or range recheck; no dynamic target swap.

## Trace and integration boundary

`trace()` returns chronological `{ms, kind, action, before, after}` rows. Mana changes have their own events; cast_start records the mana spend. Hit events report pre-gain mana; never relabel a hit as actual damage or HP delta. Action 0 is external input, not a launched attack. Canceled active actions emit one cancellation; stale events are ignored. `name(kind)` gives stable local names. Source/target identity is fixed for the instance and must be attached by adapter. Example independent synthetic candidate (period 1000, windup 200, travel 0, cast disabled): starts at 0,1000; launches/hits at 200,1200. This is the baseline test's timing hypothesis, not annotated footage.

A00/A08 must agree on a production event-queue adapter (global timestamp/phase/sequence, generation IDs, actor/target identity, cancellation, pending projectile identity, equal-time input ordering). The private queue is a local test driver; don't independently advance multiple machines to a future time and then deliver damage/death retroactively. For real integration expose pending event deadlines/one-event dispatch or translate intents to the shared scheduler, then re-run interleaved causal tests. A06/A10 supply damage and mana-on-hit inputs; A07 supplies target/range; A05 supplies pinned patch parameters. A03/A04/A24 own independent evidence and comparison. No shared header or root build edited. Continuous trace allocations are for this prototype; no production throughput measured.

## Evidence needed (freeze scope before testing)

| Candidate distinction | Discriminating authorized clip |
|---|---|
| Attack start / launch / impact | Isolated melee and ranged auto-attacks with visible animation, damage popups and frame PTS; multiple ranges; do not infer exact hit time from animation alone. |
| Speed change | Visible speed modifier and known activation time during cooldown; compare next attack deadlines (synthetic example change 1000 -> 500 at 400 gives 700 vs 1000). |
| Mana gain and lock | Readable before/after mana (bars alone may be insufficient), isolated attacks/incoming hits during and after cast; distinguish cap, spend and gain source. |
| Interrupt / death | Clearly timed CC or lethal effect during windup/cast; projectile in flight before source death and after target death. |
| Ordering | Separate multiple events by independently readable PTS intervals; ambiguous same-frame events remain unknown. |

Request A01/A03/A05: authorized patch-pinned clips, independent source/target identities, exact observable starting stats, timestamps and uncertainty intervals. Preserve original hashes and PTS, no video or bulk frames in Git, no seed/tolerance fitting on holdout. Unknown remains unknown. Real evidence eligible/compared = 0/0; mismatch count not measured. G2 remains BLOCKED_REAL. See HANDOFF.md for verification.
