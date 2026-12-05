# Quality and timing protocol

## Report timing honestly

Use a monotonic timer (Python perf_counter) for actual steps. Capture probe, decode/scan, candidate planning, extraction, semantic review if timed, export/validation, end-to-end if measured. Separate tool runtime from model/Vision/review/orchestration. Avoid double counting nested timings; if a prior tool timer already includes probe, do not add probe twice. If end-to-end model wall time unavailable, say not measured. Report hardware/runtime if actually inspected, source width/height, original PTS/FPS, total frames, decoded count, sample/candidate counts, and exact ranges reviewed semantically. Throughput = decoded frames / measured decode-scan seconds; real-time ratio = processing seconds / media seconds. Clearly distinguish tool-only throughput and end-to-end semantic throughput. Long-match extrapolations are conditional estimates, not benchmark results. Roll-down and combat can be more complex than static planning.

## Accuracy vs coverage

- Decode coverage = decoded native frames / actual source frame count. Semantic coverage = fields with observations / requested field opportunities. Inferred continuity is not observed coverage. Visibility and review gaps must be explicit.
- For independent ground truth, select held-out source(s), not the same clip used to tune templates; annotate from raw footage separately, with agreement/second reviewer for ambiguity. Mark inherently unobservable as excluded or unknown under predeclared rules. Include multiple sets/resolutions, layouts, players and actions. Do not report precision/recall from unlabeled candidates or a visual reread of your own outputs.
- Field measures: exact values for stage/HP/gold/XP; five-slot exact identity/price, full shop exact; board/bench occupancy, identity, stars, item identity/holder, hex accuracy; per-player lobby fields; source/target ability attribution. Compare units with one-to-one matching; track ID switches and missed/duplicate instances. For stars compare within same champion and calibrated view; validate a classifier on held-out examples before using numeric probability.
- Event measures: one-to-one match by event type, owner, involved unit/slot and predeclared timestamp tolerance (e.g. 1-3 source frames for first visible transition). Report TP/FP/FN, precision, recall, onset absolute error, duplicates and unknowns. Treat uncertain predictions separately. Do not confuse a display transition with exact server action time.
- Test cases: slow planning, fast consecutive rolls, free/discounted roll, purchase/merge, sale vs drag, XP and transient UI, bench swaps, scouting cuts, hidden HUD, low-res icons, star upgrades same champion, item craft/equip, augment/carousel, end of combat, overlapping skills, offscreen/obscured opponent. Include no-event negatives. A clip with no rerolls cannot validate reroll recall.

## Exit gates

1. Source access and verified native frame scan or explicit partial scope.
2. Evidence for every confirmed event and observed field, exact timestamps, no guessed values.
3. Multi-pass review for hardest domains; enumerate unresolved tracks/icons/casts and recovery attempts.
4. Structural validator passes; human/model semantic review and independent accuracy are separate.
5. Export report, timeline, events, coverage and evidence paths. State all limitations and benchmark scope.

Suggested future acceptance goals only after held-out labeled tests: high precision and recall (e.g. >=99% for visible economy events, >=95% visible field coverage); do not claim these thresholds were achieved without results. Tune separately for board/stars/items/combat rather than using one aggregate score.
