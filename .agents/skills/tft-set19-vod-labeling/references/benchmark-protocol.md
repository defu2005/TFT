# Set 19 VOD benchmark protocol

This is a registration and scoring protocol. It is not evidence that a benchmark has run. Acceptance requires multiple fresh Extra High sessions, valid raw files, 100% in every frozen domain, and a score reproduced in an independent Cloud.

## Register each revision before running models

Record the benchmark/revision, protocol/schema/prompt/package/validator/scorer SHA-256, full command lines, source VOD and match IDs, creator, exact segments and VOD time interval, Set/patch and whether each is observed or inferred, rights basis, split, case IDs, required fields/intervals, annotation and adjudication revision, sealed-key location, and retention period.

For every source and run, record original media and transport hashes, dimensions, native decoded FPS, stream index, frame count, source time base, first/last PTS, `frame-map.json` hash, each image hash, exact source-to-transport PTS transformation, model/mode as displayed, authorized account/workspace, request ID/chat ID in private storage, UTC start/end, attachment names/hashes, actually inspected frames, media pixel-access evidence, raw output hashes, package version, command and runtime. A public URL does not establish rights to upload or redistribute media. Keep private URLs, credentials, media, raw outputs and gold labels out of public GitHub.

## Current source candidates and split

| Source | Known facts and hashes | Assignment and status |
|---|---|---|
| `twitch/2947165302`, k3soju | Public metadata title “NEW SET CHALL…”, uploaded 2026-12-02, duration 42,505 s. Existing repo holdout: Set 19; patch 19.1 inferred; 1080p60; 5,461-frame segment; `1/90000`; first PTS `94109940`; media SHA-256 `eddf29e9db34eb30aeb7eb1d66aea505a4a7f881ce3abc56c6a77752c9fcb3b3`. Separate scout pilot: 1,200 frames; first PTS `279722970`; source SHA-256 `a42769ee126f2c7cfd9b6534247ebedad69ed90eb75822f4e1b99a991e0e82f9`; MP4 SHA-256 `b85745708d94084ac2482c1ba08471183d14d6c9882452ba5e29899695b3ea18`. | Candidate holdout only. Keep every cut/match/re-encode together. The 20-second scout is not a full match. Find a whole match and regenerate source/transport hashes before acceptance. |
| `twitch/2947013412`, Setsuko | Public metadata title “set 19 stim master…”, uploaded 2026-12-02, duration 46,675 s. Title claims Set 19 but does not verify every selected match. | Candidate holdout after visually verifying a whole match, Set/patch, native FPS, PTS, hashes, rights basis and match boundaries. Keep this VOD out of dev. |
| `twitch/2946515910`, Scarra | Public metadata title “2:30 a game with friends…”, uploaded 2026-12-01, duration 23,601 s. Title does not establish Set. | Candidate development VOD. The first TFT chapter shows a full match from a round 1-1 opening to an eighth-place result. Verify exact frame boundaries and Set/patch before inclusion. Keep this VOD out of holdout. |
| `twitch/2930356089`, Dokhy | Public metadata title identifies Set 19 PBE, uploaded 2026-11-16, duration 11,780 s. Issue #15 records two candidate intervals `[3000,3020)` and `[7200,7220)`, 1,200 frames and 23 images each, MP4 PTS checked against TS. | Candidate dev only, keep intervals together. PBE build/patch and full-match boundaries unverified. Exclude from acceptance until established. |

These are source candidates, not a qualified multi-VOD benchmark. Metadata was read using yt-dlp 2026.11.23 with `--skip-download --dump-single-json`. That lookup did not download full VODs or prove they contain a usable Set 19 match. Register multiple creators/VODs in dev and holdout. Split by VOD, then match. Keep all cuts, matches, images, re-encodes and repeated chats from one VOD in one partition. Reserve at least one entirely unseen VOD as final holdout. Do not use holdout in prompt examples, rubric tuning, development, or model-visible key creation. Establish Set/patch with gameplay evidence, not title alone. Record source-use permission for each selected VOD.

Decode every native frame to establish the source PTS table. Preserve FFprobe output, FFmpeg version/command, extraction manifest and transport transform. Verify the transform at each submitted frame. Do not equate playback time, MP4 frame index and source PTS without that verification.

## Full match and upload parts

Verify the match boundaries visually. Record the last pre-match frame, first in-match frame and final visible outcome or elimination. A recording ending before the outcome is incomplete. Keep match boundaries independent of transport file cuts.

Freeze the same upload manifest for A and B. Give every MP4 part a sequence number, filename, byte count, SHA-256, half-open source frame `core`, half-open source frame `context` (including any overlap), source/transport time bases and a verified PTS mapping covering every decoded transport frame. Verify that the concatenated cores cover the match exactly once, each context contains its core and every part fits the actual byte limit. If a part is too large, subdivide its core before freezing either run. If the mapping is not affine, store explicit transport PTS to source frame/PTS pairs.

For consecutive video parts made by stream copy without overlap, verify the entire source envelope before assigning the narrower scoring core. From the installed skill folder, run the command below with the parts in playback order and the selected upload byte limit. The report records decoded PTS mapping, frame ranges, and file hashes. The check also hashes decoded frames in order so adjacent parts with identical timestamp cadence cannot be swapped silently. Keep the report in private storage. This tool rejects changes to decoded pixels and does not cover re-encoding or overlapping parts.

```bash
python3 scripts/verify_transport.py SOURCE.ts PART_001.mp4 PART_002.mp4 --max-bytes MAX_BYTES > transport-proof.json
```

Treat overlap as context. For an event crossing a boundary, use the earliest possible source frame to choose its owning core and retain the whole supported interval. Deduplicate by source frame and subject, preserve disagreements as conflicts and retain unreviewed gaps when aggregating. A decode-only pass or minute anchors alone cannot certify semantic coverage. Record phase coverage and every part that failed to load.

For A, do not attach PNGs. Freeze the same evidence filenames and hashes in both runs' manifests. Put the pinned PNGs and verified MP4 parts beside the verifier frame map before checking the raw outputs. The companion can cite MP4 for an observation or event at a native frame without an indexed PNG. The Coach projection uses indexed PNG evidence. Preserve raw chat JSON byte-for-byte and report missing or incorrect references as validation failures. An offline asset check alone cannot establish that the chat inspected MP4 pixels.

## Required case registry

Freeze case IDs and denominator counts for each required `region.field` before any model output is viewed. Register source VOD/match, core interval, expected owner/subject, gold evidence frames and hashes, visibility/status, event or no-event target, and domain. Required domains:

1. Round, stage, phase, timer, and transitions.
2. POV, camera target, arena owner, scout start/end, lobby HP, player rows and elimination.
3. Gold, level, XP, reroll price, hidden HUD, buy XP versus automatic XP.
4. Five shop slots, empty/occupied/occluded, identity, tier/price, reroll, lock, buy and sell.
5. Bench and board hexes, orientation, visibility, identity, star, item, movement, merge and summons.
6. Traits/counts, augments, selection/reroll, encounters/unlocks, item equip/craft/transfer.
7. Combat tracks and sides, position, alive, cast, impact, damage, shield, healing and result.
8. Short events and confirmed no-event spans.
9. Clear, low-resolution, crop/HUD change, overlap/effects, fast change, stale HUD, partial/full occlusion, ambiguous ownership, unknown and abstention cases.

Every domain needs positive, difficult/negative, occluded/abstain, and no-event cases. If a source does not contain a required case, mark it `untested`, add a suitable VOD, and do not claim that domain passed.

## Gold annotation and dispute review

Two annotators independently label source frames without model outputs. Preserve both original files. Each observation includes source frame/PTS, region, field, owner, subject, status, value, evidence image hash and reason. Each event includes last verified before frame, narrowest supported inclusive interval, first verified after frame, endpoint PTS, owner, type, evidence hashes and unresolved cause.

An adjudicator reviews disagreements plus all owner, hidden-state, abstention, PTS and event-boundary cases. Log both labels, evidence, adjudicated label/status, rationale, reviewer and timestamp. If video cannot resolve a value, lock `ambiguous`, `obscured` or `unknown` with null. Never force certainty to inflate a score. Seal gold and its hash outside public Git and all model chats. Give the scorer read-only access only after all runs finish.

## Frozen rubric and scores

Freeze rubric, eligible cells, tolerance and exact denominators in the benchmark revision before unblinding. Any edit creates a new revision and requires rerunning every session.

Report per field and domain with raw numerators and denominators:

- Exact value/identity TP, FP, FN, and TN only for explicitly enumerated negatives. Report precision, recall and accuracy. Zero denominator means `unmeasured`.
- Owner and subject accuracy separately, wrong-owner errors, wrong shop slot/hex/track, duplicate economy projections, unsupported inferences, false observations on obscured/unknown gold, missed visible facts, and false abstentions.
- Coverage as reviewed required frame-field cells / frozen required cells. Abstention recall and false-abstention rate use their own eligible denominators.
- Event one-to-one precision/recall, missed and duplicate events, inclusive-interval IoU, start/end absolute frame and PTS error, interval width, and boundary violations. Count no-event windows.
- Input/schema, evidence-reference, frame/PTS, coverage, strict companion and preflight validity per run.

Give each frozen observation a `case_id` in the sealed labels. The scorer uses it to report `observations.by_case_field`, including missing readings, inferred or observed claims without support, and status confusion. `events.matched_endpoint_errors` reports absolute frame and PTS errors and inclusive interval IoU for detected one-to-one matches, even if the localization tolerance is exceeded. Register negative event windows in the private locked labels' `no_event_windows` array. Each window has a unique `case_id`, event `type`, and half-open frame `range`. Add `owner` or `subject` to scope a window to that exact identity. An overlapping observed or inferred claim of the registered type counts against the window. Report the clean-window count and registered denominator from `events.no_event_windows`. Keep extra observations outside the frozen cells separate until their eligibility is reviewed against the locked rubric. The scorer's JSON alone does not certify the registered coverage, required A/B sessions or cross-Cloud reproduction.

Acceptance is conjunctive. Every mandatory run must return all three files, pass preflight and strict companion checks, have no prohibited owner/PTS/evidence/coverage defects, and attain 100% for every frozen domain. Do not average domains or runs. Missing, unreadable, invalid or incomplete results remain failures. Do not change denominators after seeing model output.

## A/B execution and independent reproduction

Use independent, brand-new ChatGPT Business chats at Extra High for A and B. Confirm the active authorized account/workspace and displayed model/mode for each. Both get byte-identical prompt, schema, run manifest, MP4, frame-map, core and rubric. A gets no images. B gets the same files plus only the registered PNG evidence pack. No run sees gold, another run's answer, or post-hoc feedback. Repeat enough independent chats on each path to test stability. Log every attempt, including failures.

Require visible video details at registered start/middle/end and one randomly chosen registered frame checked against source pixels. For B, record every opened image filename/frame. A file picker result, attachment name, metadata or codec does not prove pixel access. Rejected/missing/unreadable media is `FAIL` or `BLOCKED` for that path. A separately authorized fallback is its own experiment.

Preserve raw `input.json`, `labels.json`, `coverage.json` without repairs. In private scoring storage, run and archive:

```bash
python3 .agents/skills/tft-set19-vod-labeling/scripts/preflight.py RUN_DIR --frame-map RUN_DIR/frame-map.json
python3 .agents/skills/tft-set19-vod-labeling/scripts/companions.py RUN_DIR --frame-map RUN_DIR/frame-map.json --source-media SOURCE_MEDIA
python3 .agents/skills/tft-set19-vod-labeling/scripts/score.py SEALED_GOLD.json RUN_DIR/labels.json --frame-map RUN_DIR/frame-map.json --tolerance-frames FROZEN_TOLERANCE
```

Another Cloud independently verifies the pinned hashes and repeats the same commands. Confirm source, transport, frame-map, package, prompt, rubric, gold and output hashes. Shared worker storage does not count as independent reproduction.

## Reporting and exit

The private report includes request/run table and case × field × session matrix, raw TP/FP/FN/TN, numerator/denominator, precision/recall/accuracy, coverage, abstention, ownership errors, PTS/boundary error, validator results, runtime, account/workspace/model/mode, attachment/pixel-access failures, package SHA and exact commands. The public handoff includes sanitized request IDs, code/protocol SHA, aggregate counts and blockers only.

Complete only when all registered mandatory cases ran in multiple fresh independent Extra High chats, every run passes preflight and strict checks, every frozen per-domain criterion is 100%, and an independent Cloud reproduces the scores from the pinned hashes. Otherwise keep the goal active and record the exact missing right, source, run, validator or score. Limit claims to the tested sources, account/workspace, model/mode and revisions.

## Fresh-chat regression for skill updates

For each skill or prompt update, run the changed behavior in two newly opened regular ChatGPT chats with Extra High visibly selected. Use the same revised self-contained prompt, authorized media, requested schemas and frame-map in both chats. Put no prior results or answer keys in their inputs. Pin the changed revision and input hashes, and record each chat link, mode, actual pixel access and any unexpected use of an installed skill. If an installed skill is invoked in a prompt-only test, record that attempt and rerun on a fresh chat with explicit isolation. Cover the affected fields and keep at least one legacy case if changing formatting or validation.

Keep raw JSON from both chats. Run the validators for the chosen profile and report exact phase/PTS, uncertainty, schema failures and differences by field. Inspect original-frame evidence for important disagreements. Record failed or blocked fresh-chat runs against the update. A dev regression measures the tested clips and fields. Continue to use the independent benchmark protocol for accuracy and full-match acceptance.
