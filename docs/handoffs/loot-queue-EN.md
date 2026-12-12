# Loot pickup queue: interface and handoff (EN)

Branch: `claude/loot-pickup-multi`, base `a4301481c7`. The module and its tests are in the commit series on this branch; this note is the handoff for the integration side.

Vietnamese version: `docs/handoffs/loot-queue-VI.md`.

## Scope

- Added: `packages/local-vision/tft_local_vision/loot_queue.py` and `packages/local-vision/tests/test_loot_queue.py`.
- Not changed: `loot_orb.py`, `loot_receipt.py`, `window-student.py`, the runner, the wrapper.
- The queue takes no frames, moves no mouse and reads no window state. The caller does all three and passes the results in.

## Interface

```
default_config(**overrides)  -> config dict (raises ValueError on unknown or invalid keys)
new_state(config=None)       -> state dict (never mutated by advance)
enumerate_candidates(registry, frame, *, limit=8, merge_radius=9) -> list of candidates, or None
observation(registry, frame, hud, *, t, same_round=True, inventory=None, limit=8) -> obs dict
advance(state, obs, receipts=None) -> (new_state, decision)
```

- `registry`: a `LootRegistry` whose `templates` are `(LootTemplate, dispatchable)` pairs. Only `dispatchable=True` classes can take a click.
- `frame`: must match each template's `size`, otherwise the view is `unclear`.
- `hud`: a dict with `hudDetected` (bool), `gold` (int), `level` (int) and `xp` (dict). Without a valid baseline the queue waits with `no_hud_baseline` and clicks nothing.
- `t`: milliseconds, non-decreasing across calls. A smaller `t` raises `ValueError`.
- `inventory`: a tuple of occupied slot ids, or `None` when the caller did not read it.
- `receipts`: a list of `{"track": id, "t": ms}`, sent once the caller has really dispatched the click.

Decision types:

- `{"type": "click", "track", "point": [x, y], "attempt", "settled"}`: send this click now.
- `{"type": "wait", "reason", "settled"}`: `reason` is one of `round_changed`, `view_unclear`, `in_flight`, `settled`, `no_hud_baseline`.
- `{"type": "idle", "settled"}`: nothing eligible.

Settled events (`settled` list, each with `track`, `status`, `sent`, `t`):

| status | meaning | attempt counted |
|---|---|---|
| `picked_gold` | HUD gold rose by `goldDelta`, stable on two frames | no |
| `picked_inventory` | exactly one new stable inventory slot (`inventorySlotAdded`) | no |
| `gold_source_unverified` | loose coin: gold observed as `goldObservedDelta`, not counted as its reward | no |
| `ambiguous_reward` | level or xp changed during the flight | no |
| `target_disappeared` | the target stayed absent for two frames | no |
| `no_observed_effect` | target still visible at the deadline; relocate | yes |
| `no_effect_exhausted` | still visible after `max_attempts` | yes |
| `dispatch_unacknowledged` | no receipt before the deadline | no |
| `uncertain_timeout` | evidence stayed unclear for twice the window | no |
| `ambiguous_round` | the round changed during the flight | no |

## Rules for the caller

1. Send at most one click per decision, and only when `type` is `click`.
2. On the next observation, pass `{"track", "t"}` in `receipts` once the click went out. Without it the flight ends as `dispatch_unacknowledged`.
3. Permission to click comes only from the registry's dispatch flag. Shadow classes are tracked and logged; they never click and never take the in-flight slot.
4. Pass `sameRound` as `False` when the round changed. The queue then drops all tracks.
5. Gold counts only as a HUD gold rise observed on two consecutive frames with level and xp unchanged.

## Thresholds (1920 scale; scaled by width / 1920)

- Identity radius 12 px: a same-kind pair within 12 px is one ambiguous track and gets no click.
- Merge radius 9 px for duplicate peaks in one frame.
- Receipt window 3000 ms (default, not calibrated here).
- Relocation offsets (0,0), (0,24), (26,12), (-26,12); a relocated point must lie inside the bounds 460–1320 × 220–680 and must not sit within the identity radius of another candidate.
- Maximum 3 attempts per target; tombstone 4000 ms; stale after 6000 ms.

Measured pair split (synthetic orbs, one-pixel steps): a pair closer than about 10 px enumerates as one peak; at 12 px it enumerates as two candidates and gives no click; from 13 px it clicks. The parametrized test pins 4, 8 and 12 px to no click and 16 and 40 px to click.

## Tests

Run from the repository root (the package must be on the import path):

```powershell
$env:PYTHONPATH="packages/local-vision"; python -m pytest packages/local-vision/tests/test_loot_queue.py packages/local-vision/tests/test_loot_orb.py packages/local-vision/tests/test_loot_receipt.py -q
```

Result on the tip of this branch: 40 passed (28 queue tests and 12 existing loot tests).

## Negative cases the tests cover

- A shadow class never dispatches and never takes the flight.
- A same-kind pair within 12 px gets no click.
- A removed target settles as `target_disappeared`; its neighbour gets no receipt.
- An unclear view does not age a target and does not count as no effect; `uncertain_timeout` only after twice the window.
- View loss takes precedence over target loss at the deadline.
- Still visible at the deadline: `no_observed_effect`, relocate, cap at 3, then `no_effect_exhausted`.
- A relocation onto another item is refused and the target retires as `relocation_blocked`.
- A relocation outside the bounds is not clicked.
- An unacknowledged click does not count as an attempt.
- A picked target does not come back at its point for 4000 ms.
- A low-weight target is served after at most the other targets that reached the skip limit (bounded wait, not a time bound).
- Loose-coin gold is `gold_source_unverified`, never `picked_gold`.
- An inventory change needs exactly one new stable slot; two new slots are not a pickup.
- A round change clears the tracks and settles the flight as `ambiguous_round`.
- No HUD baseline: no click.
- Time moving backwards raises `ValueError`.

## Limits

- Synthetic frames only. No real client frames, no live run, no checkpoint.
- Not connected to `window-student.py` or the runner. The receipt feed and the mouse dispatch belong to the integration side.
- The 3000 ms receipt window is the window-student default and is not calibrated here.
- Inventory is passed in by the caller. `loot_receipt.inventory_slots` (1920 × 1080 only) is not used.
- Relocation offsets mirror `loot_walk_point`; they are not checked against real orb sizes.
- There is no verified-gold path (`gold_source_verified`); loose-coin gold stays unverified.
- The 288-case bar reproduction was not rerun on this branch. Nothing in that code changed; `loot_orb.py` is unchanged.
