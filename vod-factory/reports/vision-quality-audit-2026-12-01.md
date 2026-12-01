# Vision quality audit and continuation checkpoint

Snapshot: `75dbccff729527c9de7607ad7fe899220b7d616d`, 2026-12-01 UTC. No new VOD acquisition in this audit. Do not confuse transport status `submitted` with Vision quality acceptance. No audited job is quality-complete. All 25 repo-side result/feedback receipt checksums match; this does not verify missing media/PNG bytes.

## Existing work and next review ranges

| Job (source / suffix) | Core VOD seconds [start,end) | Native decoded frames incl. context | Explicit semantic frames / evidence limit | Next |
| --- | --- | ---: | --- | --- |
| 2929514250 / 0000 | 1803–1983 | 11160 | 4 reviewed, 176/180 anchors untested; 3 inferred stage intervals, not confirmed clusters | Resume first as 9 bounded 20-second passes: 1803–1823, 1823–1843, 1843–1863, 1863–1883, 1883–1903, 1903–1923, 1923–1943, 1943–1963, 1963–1983. Reuse 4 anchors only if evidence assets match. |
| 2940354550 / 0002 | 591–596 | 539 | unknown exact semantic count; 47 evidence assets, 5 anchors, 14 observed rows | Resume modal/tooltip/owner first, then live board, bench, identities, stars, items, hexes, scouting, combat. |
| 2940354550 / 0003 | 596–600 | 600 | 12 listed semantic frames, 4 anchors, 5 observed rows | Resume same fields; do not interpret visitors as scouting. |
| 2940354550 / 0000 | 600–620 | 1380 | exact semantic-frame count uninstrumented; 20 HUD anchors, 3 observed purchases | Kiyoon regression first half; semantic re-review plus omitted deep fields. |
| 2940354550 / 0001 | 620–640 | 1382 | exact semantic-frame count uninstrumented; 20 HUD anchors, 1 observed XP event | Kiyoon regression second half; confirm ownership across 620 s edge. |
| 2929514250 / 0001, 0002 | 1983–2013; 2013–2043 | not reported (2160 manifest frames each) | no accepted submission at snapshot | Await current workers/checkpoints; do not reclaim live leases. |
| 2940354550 / 0004, 0005 | 640–670; 670–700 | not reported (2160 manifest frames each) | no accepted submission at snapshot | Await current workers/checkpoints; do not reclaim live leases. |

The four leased jobs had deadline 2026-12-01 12:41:34.907 UTC at this snapshot. Check fresh lease/attempt/receipt before any mutation. Preserve all previous attempts; do not promote historical partial records. Persist source/media SHA, frame map, half-open core, pass identity, reviewed semantic frame IDs/ranges, field statuses, candidate cluster inventory and unreviewed IDs after each pass. Resume at first uncovered range or field for the same verified media digest.

Historical deep-field gaps: Dokhy 0000 did not review board, bench, stars, items, hex positions, scouting or casts even on its 4 visual anchors. Kiyoon 0002 board observed at 2/5 only as counts/tracks with identity/stars/items/hex unset; bench ambiguous 2/5 and obscured 3/5; combat/opponent board untested 5/5. Kiyoon 0003 board 3/4 only counts/tracks; bench ambiguous 3/4 and obscured 1/4; scouting ambiguous 4/4, opponent board obscured 4/4 and combat untested 4/4. The older 40-second pilot has no deep fields in its timeline. Exact verified/unreviewed cluster totals are not available from legacy data: event rows, evidence PNG references and native scan counts are not proxies.

## 15 raw feedback items → 11 deduplicated actions

Five feedback files contain 4+2+1+4+4 items. Keep provenance and evidence in the original files. Groups: (1) bounded resumable scans, (2) camera/board ownership, (3) typed non-champion shop cards, (4) separate scan and semantic coverage, (5) explicit collapsed HUD visibility, (6) subsecond shop transactions, (7) half-open core/context ownership, (8) planner mask and roster separation (two entries), (9) live unit calibration/identity/stars/items/hex (two), (10) tooltip ROI plus avatar/cursor-motion rejection (two), (11) canonical source ticks/VOD ns (two).

## Kiyoon 40 seconds

Expected capture SHA-256 `65fce8791424dbe0c8562ba0105717d0df6a5bda6834a2059ed13ee46dd74f96`; 2402 source frames, 1280×720. Split hashes are recorded in manifests 0000 and 0001. Absolute VOD anchor is section-request based, not independently proven. Historical JSONL assertions passed for exact 40 anchor rows, 6 unavailable economy anchors, 3 subsecond purchases, 1 XP event at 620.083 s owned only by the second core, evidence ID resolution, half-open bounds and 10 receipt checksums. This was a metadata regression, not a native-media or semantic rerun. No reroll recall or complete deep Vision accuracy established.

Blocking artifacts: the original fixture media, result ZIP/checkpoint files and evidence PNG bytes were not found in the accessible Library listing or selected workspace. They remain outside public Git. Obtain the existing private handles, verify hashes, then run the native/deep review and quality gate before promoting any new skill to production.
