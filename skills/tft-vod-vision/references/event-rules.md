# Event reconstruction rules

## Time semantics

Use frame index and original clip-relative PTS in integer microseconds. Record `onset_frame` (first visible evidence), `end_frame` (last frame of event interval, inclusive), and optional `settled_frame`. When not sure, widen interval and explain. Actual click/server/input time remains null unless separately recorded. Use VOD offset only if supplied/verified; avoid floating-point accumulation. Simultaneous actions may have unresolved order.

## Economy and shop

| Event | Minimum corroborating evidence | Reject / mark uncertain when |
|---|---|---|
| `reroll` | Changed shop composition/refresh animation plus verified refresh context (price, free refresh, button, phase) | Gold -2 alone, natural round refresh, unlocking, hover or temporary disappear. Record `shop_refresh` if cause uncertain. |
| `buy` | Persistent removal of one card plus gold delta matching displayed price or new bench/board copy/merge; check before/after | Card flickers and returns, gold unchanged with no other acquisition evidence, UI hides. Free buys may exist; require other corroboration. |
| `sell` | Unit disappears from board/bench and gold increases or an explicit completed sale mechanic | `Sell for Xg` overlay or drag alone. |
| `buy_xp` | XP increase and gold cost or explicit free XP action | Passive round XP, transient numerator, level badge alone. |
| `level_up` | Persistent level change, verify settled XP denominator | Temporary UI inconsistency. Distinguish purchase and resulting level-up as linked events, not two gold costs. |
| `income` | Visible gold increase and income/round context | Sale/reward/unclear. |
| `shop_lock` | Visible persistent lock state change | Hovering lock. |

Capture each reroll individually even if multiple fall in 50 ms. Save all five slots before and after every observed shop refresh; incomplete slots explicitly unknown. No fabricated card names from patch pool or probable compositions. Distinguish same champion repeated in multiple slots and unit copies.

## Units and items

- `drag`: sale/drop zone appears or model follows cursor, with start/end and unit if identifiable. May be no movement. Record `move` only when settled source/destination differ; `swap` links two tracks; `bench_to_board`/`board_to_bench` must have evidence on both. Count a move as linked to the drag rather than double-counting as two independent user actions.
- `upgrade`: persistent explicit star/badge change plus merge/copy/animation evidence; same-champion calibrated scale/tint can support inference. Do not infer from size alone. See deep-vision guide. `star_change_candidate` if not resolved.
- `equip`, `craft`, `transfer`, `item_gain`, `item_loss`: track icon before and after and holder. Infer cause only if source and destination/crafting evidence supports it. No automatic item assignment to nearest unit.
- `augment_offer`, `augment_reroll`, `augment_pick`, `carousel_pick`, `reward_claim`: distinguish displayed offer, actual selection and acquisition. Record choices and alternatives only when visible.

## View and combat

- `scout_start`, `scout_switch`, `scout_end`: identify board owner separately from player identity. HUD obscurity is visibility, not missing video. No implicit gold changes while scouting.
- `round_start`, `phase_change`, `combat_start`, `combat_end`: match stage/phase UI, board movement and fight context. Do not infer full round from a partial clip.
- `cast_candidate`, `cast`, `projectile`, `impact`, `damage_display`, `heal_display`, `shield_change`, `unit_death`, `summon`: use multi-signal temporal tracking. Record visual animation, release and impact separately. Causal attribution requires evidence, not merely proximity or timing. Unknown skill/target is allowed on a confirmed cast. Do not turn candidate casts into confirmed actions by filling plausible names.
- `combat_outcome`, `hp_change`, `streak_change`, `mechanic_progress`: read before/after exact values and source player. If HP animates 74->73->72->68, report display transitions and aggregate -6, not necessarily four server damage events. Track result and associated opponent if verified.

## State reconciliation

Construct state before, transition, settled after for each event. Reconcile known gold, XP, copy count, board occupancy, item inventory and traits. Unknown/unobserved deltas remain unknown; do not force accounting to balance by inserting a purchase/sale. Equal before/after does not prove no events in the hidden interval. Store inferred continuity separately and retain conflicting direct observations.
