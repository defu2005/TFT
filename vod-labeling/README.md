# Set 19 VOD labeling

`tft.vod.input.v1.schema.json` is the unmodified contract from commit `64af37199ddce6e07b6d2dba0e2464a7d234e464`. The upstream contract and training exporter are on the Set 19 branch. The synthetic compatibility example comes from the same commit. Keep extension fields in the companion documents so existing Coach imports accept `input.json`. The standalone validator accepts historical v1 event detail shapes. The companion command also applies the stricter event detail profile for newly produced labels.

## Prepare and validate a clip

From the repository root with Python 3.11+, FFmpeg and FFprobe:

```bash
python -m pip install -r vod-labeling/requirements.txt
python vod-labeling/pack.py SOURCE.ts RUN/pack --frame 240 --frame 600
python vod-labeling/companions.py RUN/result --frame-map RUN/pack/frame-map.json --source-media SOURCE.ts
python vod-labeling/score.py PRIVATE/locked-labels.json RUN/result/labels.json --frame-map RUN/pack/frame-map.json --tolerance-frames 2
PYTHONPATH=vod-labeling python -m unittest discover -s vod-labeling/tests -v
```

The pack decodes all native frames for timestamps and exports untouched PNGs at one-second anchors and requested frame numbers. Use native-FPS candidate scans and extra frames around changes before claiming event coverage. The pack records its semantic review count as zero. Pass repeated `--required-field region.field` options to enforce the review scope for coverage. Give both sides distinct location keys, such as `near-side:r0c0` and `far-side:r0c0`, independent of which player owns each side. Preserve the original media and its hash if you remux an MP4 for upload. Record and verify the transport-to-source PTS transform at every frame.

By default the pack owns its whole clip. For adjacent input files, assign disjoint half-open cores in the v1 `source.core` and coverage. Overlap is context. Reconcile events against the original source PTS before merging. Keep each interval of missing visibility after reconciliation.

## What the chat returns

- `input.json` uses only the pinned v1 fields. `source.media_sha256` is the original source for the supplied frame map. Reference pack assets by relative names and SHA-256. Pick the established Coach projection of self and one opponent when supported by evidence.
- `labels.json` contains `source_sha256`, `observations` and `events`. An observation has `frame`, `pts`, `region`, `field`, `owner`, `subject`, `status`, `value`, `evidence` and, when needed, `reason`. Use a stable `subject` such as `r0c0`, `far-side:r0c0`, shop slot, leaderboard row or track ID to distinguish observations of the same field. Keep ownership in `owner` for scoring. Evidence lists the pack filenames. Represent camera and occupant roles as distinct fields. For combat, use independent track IDs and fields for identity, position, stars, items, side and alive state. Events have `type`, `owner`, `subject`, `status`, `start` and `end` points with frame and PTS, `evidence` and optional `reason`. Event bounds are inclusive.
- `coverage.json` contains `source_sha256`, clip `core` as `[from, until)`, `frames_decoded` and `fields`. Each field lists contiguous `{"range":[from,until],"status":"reviewed"}` entries covering the core. Other statuses are `obscured`, `ambiguous`, `unreviewed` and `not_applicable`, each with a reason. Declare gaps even when a field never appears. `reviewed` requires actual semantic inspection of that field across the interval.

For a known Coach `self.gold`, `self.level`, `self.xp` or `self.reroll_price`, include exactly one matching rich `economy` label at the same frame. Use the same field name, the POV player ID or the alias `pov`, and the Coach value shape. A rich inferred label can support an inferred projection. A nameplate reading belongs to its own region. Keep the economy field unknown when its panel is hidden.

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
