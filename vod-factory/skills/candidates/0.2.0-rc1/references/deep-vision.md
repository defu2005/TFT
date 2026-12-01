# Deep Vision: unit identity, stars, equipment and combat

## Contents
1. Multi-pass workflow and evidence hierarchy
2. Spatial calibration and unit tracks
3. Identify champions on own and opponent boards
4. Recover star level from badges, scale and color
5. Recognize items and bind them to units
6. Reconstruct combat and individual casts
7. Reconciliation, stopping rules and examples

## 1. Multi-pass workflow and evidence hierarchy

Apply to each distinct board visit and each fight. Do not simply mark an entire domain partial after one screenshot.

1. **Context pass**: inspect full frames and identify owner, round, phase, camera, orientation, HUD layout, source resolution and visibility. Track scene cuts at native FPS. Separate player board, opponents, bench, carousel, shop, clones/summons, damage panel and Team Planner. A player's Little Legend is not a combat unit.
2. **Inventory pass**: enumerate every visible occupied cell and persistent combat object. Give each provisional unit a track ID scoped to match/owner/fight. Never use champion name as a unique unit ID; duplicate champions exist. Maintain `unknown_unit_...` if identity is not resolved.
3. **Reference pass**: build a same-match atlas of confirmed labels from tooltips, readable shop cards, named planner cards, damage portraits and clear models. Store champion, Set/patch if known, skin/variant, stars if separately confirmed, angle, frame, crop and source. Portrait and model atlases are separate; a matching portrait is not proof that an unrelated model is the same champion. If needed, consult version-matched public/official reference art or ability descriptions when permitted and accessible. Record exact reference provenance. Do not use a different Set as ground truth, and never require TFT Coach.
4. **Deep crop pass**: use native pixels and enlargement of model silhouette, star badge, item bar, portrait, and HP/mana separately. Keep the original full-frame context. Extract multiple clear frames before/during/after animations, not one blurred frame. Use `scripts/unit_evidence.py` for batched, exact-frame crops and geometry measurements. Do not use generative upscaling or image restoration as evidence.
5. **Temporal pass**: use all native frames around appearance, moves, swaps, purchases, merges, item changes, casts and disappearance. Track from a confirmed anchor in both directions; retain alternative assignments through occlusions. Re-identify after cuts rather than carrying an ID across blindly.
6. **Constraint pass**: reconcile shop, bench, board count, visible traits, same champion copies, item inventory, damage portrait, stage and combat evidence. Treat patch rules as constraints only if verified. Contradictions cause a second review, not an automatic overwrite.
7. **Final review**: inspect unresolved tracks with a different frame, crop, cue or camera visit. Record each attempted method and precise blocker. Report confirmed, inferred, ambiguous, occluded, unreviewed and not-applicable separately for every field.

Evidence hierarchy: readable in-game name/number/explicit icon label at a known frame > verified same-match exact template or unambiguous visual correspondence > multiple independent consistent cues > one weak cue. Use direct observations for visible facts; identity/causal conclusions built from indirect cues are `inferred` even if very plausible. Rank candidates with qualitative supporting and contradictory evidence, not arbitrary confidence percentages. Do not multiply correlated cues (size and area from the same box) as independent evidence. Do not assert a probability without calibration.

## 2. Spatial calibration and unit tracks

- Calibrate board hex centers from the visible grid (often visible during drag). Use at least four widely separated correspondences for perspective mapping; use actual observed centers rather than assuming a uniform screen rectangle. Save grid center points or a homography per board/camera configuration. Confirm orientation for each owner; opponent rows may be mirrored. Define rows from the owner's front to back and columns from their left to right; record convention and whether it was verified. Distinguish rendered screen pixels from logical board cells.
- Locate model ground contact/shadow, not weapon tip, health bar or effect centroid. Use nearest calibrated hex only when the ground point is unambiguous. Mark uncertain adjacent hexes as candidates. Do not infer hex position in mid-flight or mid-drag; record transient coordinates and settled cells separately.
- Calibrate bench slot centers separately for each view. When bench is off screen, mark not visible; do not assign empty slots.
- For each frame/crop, record bbox, ground point, HP/mana bar anchor, badge crop, item strip crop, silhouette polygon when possible, owner and track ID. Do not include large spells, health bars, shadows, weapon trails, minions or adjacent champions in the body box/mask.
- Between frames match using ground position, displacement, appearance, bar anchor, silhouette, item layout, star marker and ownership. Optical flow and template comparison may propose matches, but Vision must verify ambiguous crossings. Allow temporarily occluded tracks and track splits/merges. No forced nearest-neighbor assignment during overlap. Track the same unit by stable ID across moves; after an unresolved disappearance/reappearance, keep alternative identity links.
- Use stable frames in planning and scouting for rosters. During combat, distinguish initial roster, moving unit, alive/dead, summoned units, target dummies and temporary transformations. Preserve roster even if unit subsequently dies.

## 3. Champion identity (including opponents)

For each track, compare a batch of 3-10 sharp observations under varying poses and at least one full board context. Look for body silhouette, proportions, weapons, hair/headgear, clothing patterns, armor, distinct accessories, locomotion/idle animation and attack/cast animations. Color is supporting only. Use a verified same-Set atlas to narrow candidates; never identify a champion just from one similar color or size.

- **Direct anchor**: readable name in a tooltip or a named portrait with a clear association to this unit. A shop purchase followed continuously into a new bench slot can anchor identity. A damage panel portrait matched to a named planner/shop portrait may identify the damage row; link the row to the model only if correspondence is established independently (tracking, distinct model/ability, unique roster constraints).
- **Opponent reconstruction**: enumerate each track and item bar before naming. Build candidates from readable trait counts, known models, bench duplicates, later scouting visits, eventual fight footage, visible damage summaries. Use known roster/trait constraints to prune candidates, not to invent unique solutions when multiple lineups fit. Never assume the opponent plays a popular composition or copies the streamer. Distinguish actual traits from planner suggestions and temporary trait bonuses.
- **Resolve ambiguity**: compare silhouettes at matching angles; check skill animation and named portrait later in the VOD. If two candidates remain, store both with evidence for/against and leave name null or explicitly inferred. Track stable visual IDs for unknowns so later evidence can backfill inferred identity with an audit trail, not rewrite prior observations as direct facts.
- **Count**: report separately occupied board slots, visible tracks, identified names, star counts, item-bearing units and verified item names. A count of 5 units does not mean 5 recognized champions. Unknown bench occupancy is not a zero count.

## 4. Stars from visual cues: badges first, then geometry and color

The hypothesis that a higher-star version of the same champion is larger and/or has a different tint can be useful. It is not a universal or sufficient rule. Calibrate on the actual Set, patch, skin, board perspective and unit. Different champions naturally have different sizes; traits, temporary buffs, transformations, camera zoom, perspective, pose, animation and particle effects change apparent size and color.

### Pass A: read explicit indicators

Crop the health-bar star/badge at native size and 3-6x nearest-neighbor zoom. Some layouts use a geometric badge or different color next to the bar rather than literal star glyphs. Inspect a tooltip, portrait star marks, merge animation or another clearly labeled example to establish the mapping (1/2/3 or additional tiers if present). Do not assume a color mapping from another patch. Record the actual badge shape/count/color as an observation even if star mapping is unknown.

### Pass B: same-champion scale calibration

1. Establish confirmed star exemplars of the *same* champion and same model/variant, preferably before and after a clearly observed upgrade in this VOD. If unavailable, use verified reference clips with compatible patch and camera. Do not assume all champions have the same growth factor.
2. Mark the model-only bbox and ground point on multiple idle frames; reject motion, overlap, large weapon extensions, shadows, effects and temporary growth. Store frame IDs and pose/lighting notes. Correct perspective: measure a nearby hex center-to-center distance or another local board scale reference; compare `body_height_px / local_hex_width_px` (also model width or silhouette area normalized by scale squared). A homography on the floor is useful for position but does not magically recover vertical 3D scale. Prefer same cell, same view and comparable pose.
3. Compare medians and ranges across at least several clean frames per star exemplar. If ranges overlap, do not classify. The included crop helper outputs these descriptive metrics, not star labels. Never fit a 1/2/3-star classifier from one different champion per class.
4. Check apparent scale increase/decrease only when the identity track and view are stable. Require independent support (badge, merge, tooltip, portrait, or observed copy consumption) before upgrading a claim to strong inference. A larger silhouette alone cannot establish a star count.

### Pass C: color and model changes

Compare masked body pixels, not whole screenshots. Inspect hue/saturation/value and distinctive model/material details under the same lighting and camera; use masks excluding HP/mana bars, star markers, item icons, arena background and damage/ability VFX. Use hue distributions of sufficiently saturated pixels, not one average RGB color. Record possible gold/silver/tint/outline changes only when verified for this champion and patch. Check whether the difference disappears when a buff, shield or animation ends. Compare actual pixels; nearest-neighbor enlargement adds no new detail.

### Pass D: track upgrade evidence

Identify multiple copies converging/vanishing, upgrade animation, persistent badge change, settled new unit, and any observed purchase or special mechanic. Reconcile the copies with patch-specific merge rules; do not blindly assume every upgrade consumes three copies or happens exactly at a purchase. Record pre/post stars, consumed track IDs if visible, first visible transition and settled time. If only size/color changes, output a `star_change_candidate` with `ambiguous` status rather than an upgrade.

For the Kiyoon clip, two different shapes/colors beside HP bars are visible on scouting and self-board frames. This is a useful feature to extract. It does not independently calibrate all star levels, nor prove a universal size or tint rule. No 3-star upgrade was independently demonstrated in this clip.

## 5. Item recognition and ownership

- Extract item rack, item icons attached to every unit bar, shop/carousel icons, tooltips, item anvils, special mechanic rewards, and any visible equipment panels. Label location and current view. Equipment slots, inventory slots and temporary effects are different. Store raw icon crops even when not identified. Use `unknown_item_...` visual IDs to follow the same icon across frames.
- Build patch-specific item atlas from readable tooltip names and verified icons. Distinguish components, completed, radiant, artifact, emblem, support, special Set items, temporary granted effects and variants; verify rules for this patch. A similar color is insufficient. Compare icon silhouette, borders, inner glyph, gradients, corner markers and tooltip text. Inspect 3-6x zoom across multiple clean frames and reference side-by-side. Template matching may rank candidates, but the Vision model must resolve or reject ambiguous ones. No generic OCR required.
- Bind icons to the correct unit by anchoring to its health bar/item strip or selected tooltip, not simply nearest body. Track owner and unit ID as the bar moves; during overlap require persistent association before/after. Separate `item_present` (visible icon), `item_name` and `item_owner` evidence. Seeing an icon alone does not identify its exact item or holder. Do not assume all units have empty item slots when overlay is hidden.
- Equipment event: track drag/source inventory slot and cursor when visible, disappearance of source icon, new persistent icon on destination unit, unchanged/changed inventory and before/after state. An attempted drag or hover is not a completed equip. Item may be automatically granted, moved or removed by a mechanic; if reason unknown record only observed change. Craft: reconcile component disappearance and new product icon with verified recipe; do not force a known recipe onto a visually ambiguous icon. If only final item is visible, craft method/time is unknown.
- Report `item_identity`, `holder_identity`, `item_appearance`, `item_disappearance`, `equip`, `craft`, `transfer` separately. For each unresolved icon, output candidates, best crop, obstructing overlay/low resolution reason, and whether a later tooltip, better native source or reference could resolve it.

## 6. Combat and individual abilities

### 6.1 Establish fight and roster

Record round, owner, opponent, pre-fight board positions, known stars/items/traits, fight start, combat-only summons, initial HP/mana indicators, and outcome. Define actual unit tracks for both teams. Distinguish PvP, PvE, ghost board, practice preview and fight footage shown during scouting. Do not link a fight to the wrong opponent based on a quick camera switch.

### 6.2 Track units and signals at native FPS

Use continuous frame scan plus dense frame crops around every candidate burst, motion/animation, projectile, mana change, shield, knockup/stun, HP bar change, floating number, death and respawn. During combat, use smaller moving crops anchored to track IDs and full-frame sheets for context. Use optical flow and frame difference to propose motion, not proof of attack ownership. Follow both teams with stable IDs and ground points. Track each visible health/mana bar, approximate fill fraction, shield bar, status icon, number, projectile trajectory and effect region. Pixel ratios are visual estimates, not exact HP/mana points unless a readable numeric display or verified denominator permits conversion. Do not assume bars update synchronously.

### 6.3 Identify each cast

Build an ability atlas using observed animations and version-matched descriptions if available. Include champion identity, animation phases (windup, release, impact), projectile/VFX shape, target pattern, buff icons and mana behavior. For each candidate, inspect consecutive source frames spanning pre-cast, release, contact and recovery. Check multiple cues:

- Champion track and body animation; change from idle/basic attack to distinctive windup or effect.
- Mana threshold/reset/change and cast/status animation. Mana change alone is not proof; items, drains, passives and special mechanics can change mana.
- Projectile origin/path or area effect origin; correlate with source track, not simply nearest unit.
- Impact frame and visible target track(s); persistent shield/debuff, displacement, damage number or bar change.
- Consistency with known patch-specific ability and later repeat casts. Basic attacks, periodic trait damage, item procs, simultaneous spells and reflected effects may look similar.

Write separate `cast_candidate`, `cast`, `projectile`, `impact`, `damage_display`, `heal_display`, `shield_change`, `unit_death` observations/events where evidence exists. Each confirmed cast should carry source unit, skill name or unknown, visual windup/release/impact timestamp(s), target(s) if attributable, and evidence on both source and destination. For AoE, store effect region and possible/confirmed affected units separately. When cast identity is strong but exact target/source damage is not, retain the cast and leave uncertain fields null. Do not assign every floating number to the nearest attacker.

### 6.4 Attribute damage carefully

A visible damage number is an observation, not proof of causal source. Use projectile/effect contact, unique temporal separation, target state and matching skill signature together. With overlapping casts, shield absorption, healing, multi-hit effects or compression, mark damage source/target ambiguous and list alternatives. Do not infer exact damage from HP fraction without known max HP, and do not assume displayed damage equals effective HP loss. Damage panel totals can verify approximate end-of-fight contributor identity and totals, but do not reconstruct per-hit sequences by subtraction without evidence. Record all observed panel values and their frame; cumulative panels may refresh after the event.

### 6.5 Review and outcome

Review all candidate combat intervals and periodic quiet checks. Verify first/last occurrence and visible bounds at native PTS. Use `cast_unknown_...` rather than invented skill names. Record winner/loser, HP delta, streak, surviving units and special trait progress when visible. HP tick animation timestamps are display time, not server tick time. A full combat simulation requires more than the observed video; do not claim exact internal RNG, cooldown, hidden target selection or damage calculation.

## 7. Reconciliation and stopping rules

Before reporting a field as unresolved, perform at least two distinct useful attempts if evidence exists: alternative crop/frame, same-match reference, temporal tracking, or a corroborating UI panel. For scale/color compare against a genuinely confirmed same-champion example, not an unrelated unit. If the required data never appears or the view is obstructed, further FPS or enlargement cannot create it. Document attempted methods and one of: `source_occlusion`, `low_resolution`, `motion_overlap`, `unknown_patch_reference`, `identity_conflict`, `causal_ambiguity`, `not_reviewed`, `event_not_present`, `source_unavailable`. Separate improvable recognition problems from unavailable information.

Example: a scout board has 5 distinct visible HP bars; one shows a silver-shaped badge and another orange-shaped badge. Record 5 visible tracks, shapes and coordinates. If the badge-to-star mapping is independently verified in this recording, use it; otherwise leave stars unknown and compare the same champions at other visits. Do not claim all 5 champion names/items just because all 5 bodies are visible.

Example: the same champion appears bigger after a merge, its badge changes and two other copies vanish. Record observed changes and infer upgrade with these linked observations. If it only becomes bigger while casting and returns to original size, reject the upgrade hypothesis.

Example: a mage projectile reaches two enemies while a melee attack occurs at the same time. Record the projectile path and both damage displays; if one number could belong to either source, leave that number's source ambiguous. The total damage panel does not fix causal ambiguity.
