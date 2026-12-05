# Field-level extraction guide

For each field keep value, status, owner/view, source frame, evidence, and reason. Use native visual evidence; no external catalog as observed data. Treat the table as a checklist, not a promise of availability.

| Domain | Read / derive | Verification and traps |
|---|---|---|
| Match clock | stage, round, phase, countdown, planning/combat/carousel/augment/transition | Read top HUD; distinguish elapsed video, VOD offset and in-game round. Do not infer stage from elapsed seconds. |
| Economy | gold, income breakdown, interest, streak, roll/XP price, level, XP current/required, shop odds | Gold zero is valid. Tooltip values may be projections. Level badge can remain visible during scouting; distinguish player. Record exact displayed XP including transient numerator/denominator. |
| Shop | five indexed slots, champion/offer, price, tier, visible traits, lock, free refresh | Each slot has `kind`: champion, offer, empty, unknown. Price is actual displayed cost, not necessarily tier. Empty after purchase differs from hidden UI. Capture refresh before/after and all slots, even identical champion repeats. |
| Board | occupied cells, capacity, unit IDs, name, stars, items, position, owner | Use deep-vision guide; record actual hex only after calibration. Count separately known identities and occupied slots. |
| Bench | 9 slots if actual layout supports 9, unit IDs, name, stars, items | Use visible slot centers; other Sets may differ. Distinguish temporary drag vs settled placement. |
| Traits | name, current count, active threshold, next threshold, emblem/modifier, tooltip | Read exact counts even inactive. Trait counts alone do not identify all champions. Special thresholds and bonuses depend on patch. |
| Augments | offers (all visible), rerolls, chosen name, tooltip text, choice time, effect | Seeing selected augment later does not establish selection time or alternatives. |
| Inventory/items | components, completed items, item rack, icons, holders, equip/craft/transfer | Separate raw icon, identity and owner. See deep-vision guide. |
| Special mechanics | cashout, reward choice, stack/progress, portals, counters, special shop | Preserve exact original UI text and units; separate current vs projected. Only interpret rules verified for current Set. |
| Scouting | target player, board view interval, stage, snapshot roster/traits/items, benchmark visibility | Identify owner via labels and UI, not assumed board skin. Do not read scout's own HUD as target state. Record rapid switches and unknown targets. |
| Lobby | 8 player rows when present, names/IDs, HP, level, placement, streak indicators, pairings | Track by name and visual identity; ranking reorder is not HP change. Distinguish duplicates/obscured names. |
| Combat | opponents, pre/post roster, alive/dead, effects, damage/healing panel, result and HP change | See deep-vision guide; separate displayed values from inferred cause. |
| Carousel | available visible units/items, pick order, selection and acquisition | Separate unit/item visible from confirmed pick; no inference about offscreen choices. |
| Planner | name, desired unit list, positions, desired items | Intent/reference only, not current board or confirmed future action. |
| Tooltips | readable tooltip name, description, stats and source unit/item/augment | Hover is not selection or transaction. Preserve raw text where legible; partial text stays partial. |

## Evidence and alternatives

Use crops at native resolution and 2-6x nearest-neighbor zoom for numbers/icons. Inspect both the whole frame and crop. For unclear text, find another clean frame showing the same UI element; never convert blur into fabricated letters. Mark the field `ambiguous` and list candidates if necessary. For each hard field (identity, stars, items, casts), use multiple independent cues and retain a track ID even when the semantic label is unknown. Never treat an unavailable observation as an observed zero.

## Detailed output fields

For unit tracks: `unit_id`, `owner_id`, `board_kind`, `cell`, `ground_px`, `bbox_px`, `name`, `name_candidates`, `stars`, `badge_description`, `star_candidates`, `scale_metrics`, `color_features`, `items`, `hp_display`, `mana_display`, `alive`, `summoned`, `evidence`, `visibility`. A field can be represented as its own observation (`field: unit.<id>.stars`, etc.) so one verified property does not make the rest verified.

For item tracks: `item_id`, `icon_description`, `item_name`, `candidate_names`, `holder_unit_id`, `rack_slot`, `variant`, `evidence`, `first_seen`, `last_seen`, `change_reason`. For combat: `fight_id`, `source_unit_id`, `ability`, `target_unit_ids`, `candidate_targets`, `windup`, `release`, `impact`, `displayed_amount`, `effect_region`, `evidence`, `causality_status`. Use exact frame IDs and timestamps, null for unresolved properties.
