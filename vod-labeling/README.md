# Set 19 VOD labeling

`tft.vod.input.v1.schema.json` is the unmodified contract from commit `64af37199ddce6e07b6d2dba0e2464a7d234e464`. The upstream contract and training exporter are on the Set 19 branch. The synthetic compatibility example comes from the same commit. Keep extension fields in the companion documents so existing Coach imports accept `input.json`. The standalone validator accepts historical v1 event detail shapes. The companion command also applies the stricter event detail profile for newly produced labels.

## Prepare and validate a clip

From the repository root with Python 3.11+, FFmpeg and FFprobe:

```bash
python -m pip install -r vod-labeling/requirements.txt
python vod-labeling/pack.py SOURCE.ts RUN/pack --frame 240 --frame 600
python vod-labeling/preflight.py RUN/result --frame-map RUN/pack/frame-map.json
python vod-labeling/companions.py RUN/result --frame-map RUN/pack/frame-map.json --source-media SOURCE.ts
python vod-labeling/score.py PRIVATE/locked-labels.json RUN/result/labels.json --frame-map RUN/pack/frame-map.json --tolerance-frames 2
PYTHONPATH=vod-labeling python -m unittest discover -s vod-labeling/tests -v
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

For unit identity, stars and phase, use the [portable labeling contract](../.agents/skills/tft-set19-vod-labeling/references/contract.md#champion-identity-stars-and-phase). Both Extra High prompts use the same rules.
For individual attacks and abilities, `labels.json.events` can include [combat_action records](combat-action.schema.json). The validators recognize the new event without requiring it in older label files. The [portable contract](../.agents/skills/tft-set19-vod-labeling/references/contract.md#per-action-tracks-in-labelsjson) describes the phase boundaries and the rules for an explicitly supplied output format.

## Check the three files before scoring

The preflight command checks the three files independently and returns a JSON report, including when a submission file is missing or unreadable. It lists the first semantic timing, evidence or labeling-profile error per event, rows missing an owner, and distinct frame/field coverage conflicts. Schema errors appear in the input-file check. A failed check exits with code 1 and leaves the submission unchanged. Supply the trusted source frame map next to the reproduced PNG evidence. Run the strict companion validator before ingest.

- **Event frames.** If frame 40 still shows the old state and frame 47 shows the new state, the inclusive possible event interval is `[41, 47]`. Frame 40 is eligible as `before_snapshot_id`. Use the native source PTS of frames 41 and 47 for those interval endpoints. An adjacent visual cut may instead use `first_visible` at 41. Evidence of an earlier state remains separate from the first visible change and the settled frame.
- **Owner.** Use the actual player or the `pov` alias for player fields. The reserved owner `match` is for `round.stage`, `round.round`, `round.phase` and `round.timer_s`. Use `scene` for `camera.arena_skin`. An observed skin can coexist with an ambiguous arena owner. When ownership of a player field is unresolved, keep the observation ambiguous with a null value and describe the visual cue in its reason.
- **Coverage.** Every observed in-core `region.field` row must fall within a `reviewed` range for that exact key. For example, one observed trait count beside an unreadable one makes the field at that frame reviewed. Keep each trait's own status in `labels.json`. A reviewed image at frame 47 supports `[47, 48)` only unless the field was also inspected on more frames.

## Blind pilot

Use two fresh chats on the same verified clip. Send the same prompt and contracts to both. Offer MP4 as the only visual source to one and MP4 plus the image pack to the other. If the app rejects MP4, record direct-video access as unverified and log an images-only result separately. Verify filenames and attachments before submitting. With an MP4-only response, resolve its source frame and PTS claims to extracted PNGs and attach verified hashes offline before running the importer validator. Keep the answer files and the locks outside upload folders. For new labels, reconcile two independent reads on original frames before locking. Keep examples, pilot clips and final held-out clips separate.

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
