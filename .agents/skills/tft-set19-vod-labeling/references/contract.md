# Set 19 VOD labeling

`tft.vod.input.v1.schema.json` is the unmodified contract from commit `64af37199ddce6e07b6d2dba0e2464a7d234e464`. The upstream contract and training exporter are on the Set 19 branch. The synthetic compatibility example comes from the same commit. Keep extension fields in the companion documents so existing Coach imports accept `input.json`. The standalone validator accepts historical v1 event detail shapes. The companion command also applies the stricter event detail profile for newly produced labels.

## Prepare and validate a clip

With Python 3.11+, FFmpeg and FFprobe, set `SKILL_DIR` to this skill's folder. In the repository, use `.agents/skills/tft-set19-vod-labeling`; for a standalone installation, use the installed skill folder:

```bash
python -m pip install -r "$SKILL_DIR/scripts/requirements.txt"
python "$SKILL_DIR/scripts/pack.py" SOURCE.ts RUN/pack --frame 240 --frame 600
python "$SKILL_DIR/scripts/preflight.py" RUN/result --frame-map RUN/pack/frame-map.json
python "$SKILL_DIR/scripts/companions.py" RUN/result --frame-map RUN/pack/frame-map.json --source-media SOURCE.ts
python "$SKILL_DIR/scripts/score.py" PRIVATE/locked-labels.json RUN/result/labels.json --frame-map RUN/pack/frame-map.json --tolerance-frames 2
```

The pack decodes all native frames for timestamps and exports untouched PNGs at one-second anchors and requested frame numbers. Use native-FPS candidate scans and extra frames around changes before claiming event coverage. The pack records its semantic review count as zero. Image extraction uses a single pass through the source and checks each extracted frame against the original PTS table. Pass repeated `--required-field region.field` options to enforce the review scope for coverage. Give both sides distinct location keys, such as `near-side:r0c0` and `far-side:r0c0`, independent of which player owns each side. Preserve the original media and its hash if you remux an MP4 for upload. Record and verify the transport-to-source PTS transform at every frame.

By default the pack owns its whole clip. For adjacent input files, assign disjoint half-open cores in the v1 `source.core` and coverage. Overlap is context. Reconcile events against the original source PTS before merging. Keep each interval of missing visibility after reconciliation.

## What the chat returns

- `input.json` uses only the pinned v1 fields. `source.media_sha256` is the original source for the supplied frame map. Reference pack assets by relative names and SHA-256. Pick the established Coach projection of self and one opponent when supported by evidence.
- `labels.json` contains `source_sha256`, `observations` and `events`. An observation has `frame`, `pts`, `region`, `field`, `owner`, `subject`, `status`, `value`, `evidence` and, when needed, `reason`. Use a stable `subject` such as `r0c0`, `far-side:r0c0`, shop slot, leaderboard row or track ID to distinguish observations of the same field. Keep ownership in `owner` for scoring. Evidence lists the pack filenames. Represent camera and occupant roles as distinct fields. For combat, use independent track IDs and fields for identity, position, stars, items, side and alive state. Events have `type`, `owner`, `subject`, `status`, `start` and `end` points with frame and PTS, `evidence` and optional `reason`. Event bounds are inclusive.
- `coverage.json` contains `source_sha256`, clip `core` as `[from, until)`, `frames_decoded` and `fields`. Each field lists contiguous `{"range":[from,until],"status":"reviewed"}` entries covering the core. Other statuses are `obscured`, `ambiguous`, `unreviewed` and `not_applicable`, each with a reason. Declare gaps even when a field never appears. `reviewed` requires actual semantic inspection of that field across the interval.

### Per-frame review profile

For a registered per-frame run, pass `--per-frame` to both `preflight.py` and `companions.py` with the same `--required-field` arguments. With no required fields supplied, the check applies to every declared coverage field. Preflight also accepts the pinned `--run-manifest` for the core and field set, and enables this profile automatically if the manifest declares `"review_mode": "per_frame"`.

Every required field/frame must have a same-frame evidenced observation in `labels.json`. `reviewed` matches `observed` or evidence-backed `inferred`. `obscured`, `ambiguous` (including unresolved `conflict`) and `not_applicable` match their corresponding null readings. For `obscured`, the visibility cause must agree between files when present. All non-reviewed spans require reasons. `unreviewed` accurately describes unfinished work but fails the per-frame check. The default validator still accepts declared partial coverage. For multi-subject fields, register separate keys if each subject needs individually enforced coverage. The checker validates completeness and evidence references. Score actual readings against independently reviewed pixels.

For a known Coach `self.gold`, `self.level`, `self.xp` or `self.reroll_price`, include exactly one matching rich `economy` label at the same frame. Use the same field name, the POV player ID or the alias `pov`, and the Coach value shape. A rich inferred label can support an inferred projection. A nameplate reading belongs to its own region. Keep the economy field unknown when its panel is hidden.

Rich labels can cite a PNG listed in `frame-map.json` or an MP4 part listed in its `transports` array. A trusted source map records each verified MP4 filename, SHA-256 and half-open `source_frame_range`. Build it with `verify_transport.py` or copy the part records from an existing decoded-pixel and PTS proof for the same source. Place the cited files beside the verification map. The validator verifies file bytes, checks that an observation frame is inside the cited part, and checks that event evidence intersects the inclusive event interval. The Coach v1 projection still uses indexed PNG evidence with its exact hash. The companion can retain frame-level and event-level video findings beyond the Coach PNG projection.

For a dense visual review across adjacent verified MP4 parts, extract a half-open source window. Omit `--crop` to retain the full frame. The crop uses source pixel coordinates.

```bash
python "$SKILL_DIR/scripts/review_window.py" --frame-map RUN/frame-map.json \
  --start 9598 --end 9602 --crop 480 0 805 42 --out RUN/round-window
```

`review.json` records each extracted PNG hash and the original source frame, PTS and time base. Count semantic coverage only after inspecting pixels for the specific field. For MP4-only runs, cite the verified MP4 as companion evidence. Use an indexed PNG when the Coach projection requires it.

### Review a long match in bounded windows

Use this as a separate development workflow, or register it as a separate benchmark variant before scoring. Keep the source frame map and match-wide manifest pinned. Plan small owned cores with overlapping context from the verified transport parts.

```bash
python "$SKILL_DIR/scripts/review_batch.py" --manifest RUN/run-manifest.json \
  --frame-map RUN/frame-map.json --max-frames 1800 --context-frames 120 > RUN/review-plan.json
```

The sizes count source frames. Each window declares its half-open core, half-open context, original boundary PTS, verified MP4 parts and optional B images. Supply the exact window specification alongside an adapted prompt that asks for one core. Set `source.frame_count` in Coach and the legacy `frames_decoded` key in coverage to the full source frame-map length. Report the number of frames actually decoded or inspected by the chat separately, for example in `review_metadata.decoded_context_frames`. Record observations and coverage only inside the owned core. Use context to read the previous state or settle a change. Assign a crossing event to the window containing its earliest reported frame, then inspect the adjacent result for duplicates or disagreements.

Repeat the planning command with `--window frames-000867-002667` (substitute the ID from your plan) to create a standalone `window.json`. It includes the exact `coverage_header` to copy, context length, required field-frame denominator and SHA-256 of the source frame map. The context length describes the planned range. Report actual decoding from measured activity.

Run preflight and strict validation on each returned window. To assemble a progress ledger, repeat `--coverage WINDOW/coverage.json` with the same planning arguments. Missing windows stay unreviewed in the original match denominator.

Before merging, reconcile boundary events, player aliases and track IDs from adjacent windows against the source. Keep the producer, match and source headers fixed across windows, with the source core set to the individual window. The first window's evidence references support the merged match header. Within a window, every Coach snapshot reference must resolve locally; keep an unavailable cross-window reference null until it can be linked using reviewed evidence.

```bash
python "$SKILL_DIR/scripts/merge_windows.py" --manifest RUN/run-manifest.json \
  --frame-map RUN/frame-map.json --max-frames 1800 --context-frames 120 \
  --out RUN/merged RUN/windows/frames-*
```

Merge validates the three files per window and after assembly. It requires one submission per planned core, qualifies reused Coach IDs and updates their references. It rejects companion events with the same type, owner and subject that overlap across windows and flags records outside the authorized core or end of context. Review possible duplicates where the type or identity differs and preserve the original window outputs for replay. Successful merging preserves submitted coverage statuses and does not establish accuracy.

### Small synthetic example

The example reads gold only at frame 1 and declares the other two frames unreviewed for `economy.gold`. Its PNG is a synthetic HUD swatch. The source hash is a fixture placeholder, so this example does not verify any source video. Use the example to see the shape of [input.json](examples/input.json), [labels.json](examples/labels.json), [coverage.json](examples/coverage.json), and [frame-map.json](examples/frame-map.json).

```bash
demo_dir=$(mktemp -d)
cp "$SKILL_DIR"/references/examples/*.json "$demo_dir"/
base64 -d "$SKILL_DIR/references/examples/frame-000001.png.b64" > "$demo_dir/frame-000001.png"
python3 "$SKILL_DIR/scripts/preflight.py" "$demo_dir" --frame-map "$demo_dir/frame-map.json" --required-field economy.gold
python3 "$SKILL_DIR/scripts/companions.py" "$demo_dir" --frame-map "$demo_dir/frame-map.json" --required-field economy.gold
```

Use one observation per `(frame, region, field, subject)`. If the players of multiple leaderboard rows cannot be identified, distinguish the rows by their top-to-bottom screen positions, such as `lobby-row-03`. Use null owners for unresolved identities.
Each evidence item on an observed companion row must cover that row's source frame. A crop from a different frame cannot establish a directly observed owner's identity. If earlier evidence supports an inference, record it as inferred with a reason and preserve the current positional key.
In companion events, represent the Combat banner as `ui_change` with subject `combat-banner` and a timer reset on its own as `ui_change` with subject `combat-timer-reset`. The companion validator reserves those subjects for UI changes. Reserve `combat_start` for a window supported by board evidence that bounds the start of active fighting.

### First confirmed hit

When the run requests the first confirmed hit, label the first source frame that shows a hit landing on a target in that combat. Use target-side evidence such as a clear contact effect, a damage number linked to the target, a health or shield decrease linked to the hit, or an unambiguous blocked-hit indicator. A wind-up, swing, or projectile in flight can describe the lead-up in the evidence. These cues alone cannot establish that the hit landed. The banner and timer stay separate HUD events.

Review the board from the pre-fight transition through the candidate hit and inspect adjacent native frames. If frame 32 shows only attack motion and frame 33 first shows contact or damage, record `status: "observed"` with both endpoints at frame 33, using its source PTS. If an occlusion or missing frames could hide an earlier hit, record the known bracket as `ambiguous` with a reason. For example, last verified no hit at 30 and definite hit by 33 gives `[31, 33]`. If the clip starts mid-fight and the first hit has no supported bracket, report that coverage gap. Do not infer the exact input or server time from the display.

Use `first_confirmed_hit` in `labels.json` for this event. In the short-clip comparison format, apply the same rule to `first_combat_action`. Keep the Coach v1 `combat_start` event for active fighting onset.

### Per-action tracks in labels.json

For runs requesting detailed combat, emit one `combat_action` event per supported attack or cast in `labels.json.events`. The [combat action schema](../scripts/combat-action.schema.json) adds optional event records to the existing companion contract. Each event uses a unique, match-wide `subject` for the action instance and a stable `action.actor_track_id` for the unit. For adjacent windows, include the core or source anchor in the action ID, reconcile attempts seen in overlap, and emit each attempt only in the core owning its start. Use `kind: "basic_attack"`, `"ability_cast"`, or `"unknown"`, and a supported canonical ability name or null. Keep legacy `cast`, `damage`, and other aggregate labels when their contract requests them. They can coexist with per-action tracks.

| Field | Visual boundary |
| --- | --- |
| `action.windup` | First frame of distinct preparation through the last frame before release. Brief preparation, a stationary pose, and generic running may be indistinguishable. |
| `action.active` | First release, active strike, or channel frame through the last execution frame. A projectile already in flight or a lingering area effect can outlast the actor animation. |
| `action.finish` | First frame the actor visibly leaves the action animation, begins a different action, or is interrupted. Record `outcome` as completed or interrupted only with a supported finish. |
| `action.impacts[]` | Separate target-side events such as damage, shielding, or crowd control. Log repeated ticks and multiple targets separately. An impact can occur after the actor finishes. |

Every phase and impact has its own PTS, inclusive bounds, status, evidence and reason. An exact observed finish or impact has the same start and end. Observed phase ranges are ordered and disjoint. Use the tightest supported bracket with `ambiguous` or `obscured` when needed. Use null on both endpoints if there is no supported bracket. An empty impact list means no linked impact was established by the review. Prefer a null target when a visible effect has a supported source and an uncertain recipient. Use `unknown` for an unconfirmed action kind or outcome. A mana change or damage number alone cannot distinguish a cast from another event. The outer event bounds span its known phases and impacts.

### Output formats supplied by the run

Use Coach v1 and the companion contract by default. If a run explicitly supplies a different schema, label registry or export profile, pin its version or hash and honor its allowed fields, status values, time units and required files. Preserve track IDs, source frame/PTS, ownership, evidence and uncertainty in the mapping whenever the target can express them. For fields the target cannot represent, retain the richer readings in the companion only when the requested output allows it, and report any projection loss. Run the selected schema's validator and use the source frame-map for timing checks. If the schema or field semantics are missing, report the gap and use the provided/default contract where applicable. A default validator pass applies to the default contract only.

For a standalone JSON Schema from the run, validate the requested file with `python -m jsonschema --instance OUTPUT.json TARGET.schema.json`. Supply local referenced schemas as part of the run when needed. Use a labels-only companion check with `python scripts/companions.py RUN --frame-map RUN/pack/frame-map.json --labels-only` for workflows that request just the default companion.

## Visibility when the game or a panel is missing

For a known visibility cause, keep the unavailable value null and add the machine-readable `visibility` field to the `obscured` observation in `labels.json`. Include the same-frame evidence and a short `reason`. Add the same cause to an `obscured` span in `coverage.json` when it applies to that entire field over the span. Split spans at the first supported change or return of that field. If some subjects remain readable, keep the field span reviewed where inspected and retain causes on the individual obscured observations.

| Value | When to use it |
| --- | --- |
| `external_overlay` | Game remains visible in the capture, but a desktop/browser window, stream chat, webcam, alert or other non-game layer covers the field. |
| `off_game` | The capture is visibly showing a different scene instead of the game. Examples include a desktop-only capture or a stream break screen. Preserve the timeline without assuming game state during the gap. |
| `in_game_overlay` | An in-game modal, planner, tooltip or panel is visibly drawn over the field. |
| `not_displayed` | The visible game view or mode does not render the field. Examples include an unchecked home board during carousel, or economy hidden by the scout view. |
| `outside_capture` | The relevant area is cut off by the capture framing or layout. |

Determine phase, view and field visibility independently. Carousel can continue while the player checks their board. In the carousel view, mark the unrevealed bench and economy as `obscured` / `not_displayed`. If the player checks their board while still in carousel, keep the supported carousel phase and review each newly visible field independently. Use actual HUD cues at each boundary. Stream text is content, and is never game-state evidence just because it is on screen. A still-readable HUD field outside an overlay can remain `observed`. When two layers overlap, record the demonstrated cause for the affected field. If the cause is unresolved, omit `visibility` and explain the ambiguity. Reserve `not_applicable` for a field with no meaning in the applicable data contract, rather than a field which exists but is out of view. Existing files can omit `visibility`.

The Coach v1 projection keeps its supported status and null values. Preserve visibility causes in the companion files. For alternate output profiles, map the cause if the target schema supports it and disclose any information lost in projection.

## Champion identity, stars and phase

Read champion identity and stars independently for each reviewed champion on the board or bench. Use the same `owner` and unit `subject` (stable track ID when available) for the two companion fields, `identity` and `stars`. Look at the full board first to assign the unit to the correct owner, then inspect native-resolution crops of the model and its badge, nearby frames, and any linked cards or tooltips. In the Coach projection, `identity.value` is an object with `id` and `display_name` (use `id: null` if no verified ID is available), and `stars.value` is a positive integer when resolved.

- **Name.** A readable name tied to that unit at the target frame is `observed`. If the name is absent, compare the model, silhouette, animation or cast, portrait, and unit-linked traits where available. Record the canonical name as `inferred` when the distinctive cues support a single champion for the footage's Set/patch. Explain which cues resolved it and cite the target frame and any earlier evidence used. A shared trait or a similar color is insufficient by itself. A team-wide trait can corroborate a read only if you can attribute it to the unit (for example, it is the owner's sole champion on the board). Use the best-supported inference when it is resolved even if no name is printed on screen.
- **Stars.** A readable count of star icons or the matching rank badge on the champion's health bar at the target frame is `observed`. In the health-bar layout described below, read the badge even when no separate star icons are displayed. If the badge is absent or unreadable, look for an unbroken track to an earlier readable badge, a unit-linked purchase/deployment that establishes a one-star copy, or an upgrade with known before/after rank. Use those as `inferred` only when the track and visible interval rule out a replacement or further upgrade before the target.
- **Unresolved evidence.** Use `ambiguous` and `null` after inspection when multiple values fit, or `obscured` and `null` if the relevant UI is blocked and no supported inference remains. Assess the two fields separately. Summon and monster stars can be `not_applicable` when the UI does not assign them champion stars. Use later frames to corroborate retrospective companion labels only, and cite them explicitly. Coach decision snapshots can use evidence at or before their decision frame only.
- **Phase and banner.** Use v1 phase values: `planning`, `combat`, `carousel`, `augment` and `other`. Preparation is `planning`. Use `other` for a visible pre-fight transition after planning and before active combat, with the reason stored in the phase label. If the phase itself is unresolved, keep its value null with the appropriate status. For banner onset, count the first recognizable part of the banner (such as its distinctive chevron), even if the text is still fading in. Ignore a generic glow. With adjacent evidence use the exact first recognizable frame as both inclusive endpoints. Use a bounded interval when the frames leave a gap. The timer reset and the first board combat action retain their own timing.

### HUD cues for unit reads

| What to inspect | How to label it |
| --- | --- |
| Small metal badge attached to the **left end of the champion's health bar** | In this TFT layout, bronze means **1 star**, silver means **2 stars**, and gold means **3 stars**. Crop the badge together with the bar and unit so the evidence establishes both color and owner. In a crowded fight, follow the bar and badge as the unit moves. Use the mapping only for this matching badge layout. If a different style, a special rank, or unreadable colors leave the current rank unresolved, look for explicit icons or a same-layout reading at a nearby frame and record any temporal inference as such. |
| Health-bar fill and boxed number next to a tactician's player name | Use the fill for unit HP evidence. Assign the boxed number to the tactician's nameplate, separately from champion stars and from the economy XP panel. Neutral monsters and summons can also have bars. Establish unit kind before assigning a champion rank. |
| Sparks, colored outlines, or effects left on a hex | Review an adjacent frame as the unit moves. An effect that stays at the old hex belongs to the board position. Read star rank from the attached rank indicator or track evidence. Keep shop tier, shop price and star rank as separate fields. |
| Trait list on the side of the board | Read it as team-level evidence. Use it to corroborate a champion name only if the trait is linked to that unit, for example by a tooltip or an unambiguous single-champion board. Pair it with model, portrait or cast evidence, especially when scouting. |

## Check the three files before scoring

The preflight command checks the three files independently and returns a JSON report, including when a submission file is missing or unreadable. It lists the first semantic timing, evidence or labeling-profile error per event, all observation owner errors, and distinct frame/field coverage conflicts. With the benchmark's `--required-field` options, it reports reviewed and required frame counts per field. Schema errors appear in the input-file check. A failed check exits with code 1 and leaves the submission unchanged. Supply the trusted source frame map next to the reproduced PNG evidence. Run the strict companion validator before ingest.

For a registered run, pass `--run-manifest RUN/run-manifest.json` to preflight (or the pinned `window.json` for a window request). This checks the source frame-map SHA-256 and the registered owned core, and reads the required fields directly from the manifest. The `registered_scope` denominator comes from that manifest even when the submission has a different core.

If the browser cannot open a large labels file, save the `labels-zip-transfer.json` artifact using Copy file contents. Recover to a new file with `python scripts/recover_labels.py labels-zip-transfer.json --labels-sha256 ORIGINAL_SHA256 --out RUN/labels.json` from the skill directory. Use the hash of the original labels reported alongside the artifact. The command checks both ZIP and original hashes and preserves the raw bytes for validation and scoring.

- **Event frames.** If frame 40 still shows the old state and frame 47 shows the new state, the inclusive possible event interval is `[41, 47]`. Frame 40 is eligible as `before_snapshot_id`. Use the native source PTS of frames 41 and 47 for those interval endpoints. An adjacent visual cut may instead use `first_visible` at 41. Evidence of an earlier state remains separate from the first visible change and the settled frame.
- **Owner.** Use the actual player or the `pov` alias for player fields. Reserve `match` for `round.stage`, `round.round`, `round.phase` and `round.timer_s`. Reserve `scene` for `camera.arena_skin`, including when other camera rows are unknown. For `camera.arena_owner`, use the verified arena player as owner. For the recorder's `camera.target` and `camera.view`, use `pov` and record the target or view as the value. If ownership of a player field is unresolved, keep `owner` and `value` null with status `ambiguous` and describe the visual cue.
- **Coverage.** Every observed in-core `region.field` row must fall within a `reviewed` range for that exact key. For example, one observed trait count beside an unreadable one makes the field at that frame reviewed. Keep each trait's own status in `labels.json`. A reviewed image at frame 47 supports `[47, 48)` only unless the field was also inspected on more frames.

## Blind pilot

Use two fresh chats on the same verified clip. Send the same prompt and contracts to both. Offer MP4 as the only visual source to one and MP4 plus the image pack to the other. If the app rejects MP4, record direct-video access as unverified and log an images-only result separately. Verify filenames and attachments before submitting. Score the raw response as returned, with the trusted source map, verified MP4 parts and indexed PNGs available in the private scoring workspace. Keep the answer files and the locks outside upload folders. For new labels, reconcile two independent reads on original frames before locking. Keep examples, pilot clips and final held-out clips separate.

Score exact fields, visibility state, wrong-owner errors, planning cells, track-linked combat fields and one-to-one event matches. Report declaration coverage, visibility coverage, visible accuracy and event misses separately. The event scorer reports detection with interval overlap and localization with both endpoints within the configured tolerance. Both metrics use independent one-to-one matches. Interval width is reported separately. Zero eligible events means recall is unmeasured. The scorer uses stable subject IDs and a tolerance chosen before scoring. It consumes already adjudicated locked labels for the same source. Where clips use different report formats, map them to the common fields before scoring and retain the original responses.

## Acceptance matrix

| Group | Cases to verify |
| --- | --- |
| Camera and owner | Own planning, scout A and return, switch A to B, stale overlays, self combat away, scout others in combat, return during own combat, eliminated spectator |
| Planning and combat | All 28 cells by owner orientation, motion vs setup, summons, clones, knockback, resurrection and distinct track IDs |
| Economy | Buy, sell, paid/free roll, natural refresh, lock, drag back, buy-and-merge, automatic XP, buy XP and level |
| Set 19 and rewards | Unlock, Legendary priced above five, encounter, orb, augment selection/reroll, item equip, craft and transfer |
| HUD or layout replacement | Carousel, PvE, Team Planner, recap, tooltips, Settings, overlays, stream cut, resolution and UI scale, Double Up and reinforcements |
| Combat outcomes | End of round, rolling HP, effect source/target, shields, healing and simultaneous actions |

The first scout pilot addresses only a subset of the camera group. Require declared coverage across every requested interval, valid outputs and evidence for every observed label. Agree on per-group accuracy and recall thresholds before held-out testing, record denominators, and keep any group without footage untested.
