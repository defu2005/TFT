# A04 independent trace comparator

Read-only, standard-library Python >=3.11, plus ffprobe for media checks (FFmpeg also required by the video test). Prototype against the pinned V0.1 TSV/evidence format. Not the shared comparator or a verified TFT mechanic. All paths passed by caller; no network, fitting, seed search, or automatic time alignment. No media committed.

## Run

```sh
python3 -m unittest discover -s tests -v
python3 compare.py trace.tsv evidence.json scenario.tsv \
  --freeze freeze.json --run run.json --freeze-sha256 "$AUDITOR_FREEZE_SHA" \
  --video clip.mp4 --frames manifest.json
```

For synthetic non-video evidence, omit `--video` and `--frames`, add `--allow-synthetic`. For a synthetic clip, retain both media arguments and the opt-in. Tests generate temporary synthetic inputs and call the CLI directly; they include a hand-computed V0.1 duel and a 10-frame FFmpeg test clip. CLI emits one JSON report on stdout. Exit 0 = `match_within_declared_scope`, 1 = `fail`, 2 = `invalid` (schema, file, provenance, or parsing error). The callable `compare(trace, evidence, scenario, freeze, run, expected_freeze_sha256, video=None, frames=None, allow_synthetic=False)` returns the report or raises on invalid input. A00 should provide the legacy adapter, not replace the old API silently. Do not use an adapter that fabricates missing metadata.

## Proposed local contracts (not yet A00/A03 shared contracts)

Keep `tft.combat.evidence.v1` and the exact baseline 21-column scenario and 13-column trace TSV headers. Trace kind, time, actor, target and all numeric columns validated even outside comparison scope. Time is integer milliseconds; numeric data in the existing units, including milli-HP/mana. Damage is post-mitigation **before** shields and overkill, not displayed damage or HP loss. Do not map popup damage to a trace field without semantic evidence. Actor and target must be scenario IDs (target -1 is the V0.1 no-target sentinel). Scenario comments/blank lines accepted; unknown JSON keys, duplicates, bool-as-int, floats in integer fields, NaN, out-of-range values, and nonmonotonic traces rejected. For non-hit events the only comparable numeric fields are actor_mana_m, col, row; the other trace fields are placeholders. Omitted/null fields are unknown, not zero. All intervals inclusive.

### Freeze manifest (A03/auditor before engine run)

Example shape (replace illustrative hashes, not valid values):

```json
{
  "schema": "tft.combat.freeze.a04.v1",
  "source_kind": "synthetic",
  "set": "synthetic",
  "patch": "v01",
  "engine_commit": "6536691da6d5f6b3810454b05938f1968756df29",
  "seed": 1,
  "max_ms": 30000,
  "scenario_sha256": "<64 lowercase hex>",
  "evidence_sha256": "<64 lowercase hex>",
  "order_groups": [[0], [1]],
  "exclusions": [],
  "field_exclusions": {}
}
```

Freeze exact file bytes (SHA-256) including evidence scope, labels, intervals, ordering and exclusions. Record the freeze SHA externally before running; the auditor supplies that value as `--freeze-sha256` (never compute it from an untrusted changed file at comparison time). Source must be synthetic with notes or video with nonempty set, patch, url, rights, annotator and SHA-256; source set/patch if present must equal freeze. For source kind video (or any clip, even synthetic), additionally require freeze `video_sha256`, `frames_sha256`, `combat_zero_pts_ms` (finite decimal string in original PTS ms), `frame_ranges` (one `[first,last]` pair per evidence event, zero-based frame indices, first < last). Evidence `frame` must fall inside that bracket. Original raw video, source SHA and A01 manifest SHA must match. The `tft.combat.frames.v1` manifest has sequential frame index, exact `frame-NNNNNN.png` name, decimal-string `pts_ms` and `relative_ms`, video SHA and optional stream metadata. ffprobe independently verifies every frame PTS and count against the raw video; SHA rechecked after probing. Each evidence min_ms/max_ms must equal floor/ceil of the original PTS bracket minus combat zero; scope cannot extend past the last frame (outward integer quantization). This checks temporal consistency, not whether a depicted event or numerical label is accurate. A03 must verify the frame content, initial stats and actual patch separately. For clips where this conservative bracketing loses important information, request a versioned contract change rather than narrow the interval after running.

`order_groups` must partition every label index consecutively in declared order; singleton groups are strict order, groups with 2-32 entries explicitly permit any bijection only within that consecutive trace segment. A perfect bipartite match across time/identity/labelled fields is required. The comparator never silently permutes other events, drops events, or searches for a favorable subsequence; it reports explicit matching pairs. Overlapping time intervals do not imply unordered events by themselves; the custodian must explicitly declare the group. Independent group order remains strict. This is a limited partial-order format, not arbitrary DAGs.

`exclusions`: list of `{start_ms,end_ms,actor,kind,reason}` for genuinely unobservable windows, within declared evidence scope. No overlap for the same actor/kind and no label interval intersects an excluded window. `field_exclusions`: object keyed by string label index, mapping each excluded field to a nonempty reason, e.g. `{"0":{"shield_mhp":"occluded"}}`. No field may be both excluded and labelled. Excluded simulated rows and field slots counted separately, not called matches. The number of real events in unobservable windows is unknown. All exclusions must be independently justified and frozen before evaluation; do not use them to erase discovered differences.

### Run receipt (A00 or independent runner after execution)

```json
{
  "schema": "tft.combat.run.a04.v1",
  "trace_schema": "tft.combat.trace.v0.1.tsv",
  "freeze_sha256": "<externally pinned freeze SHA256>",
  "trace_sha256": "<actual stdout file SHA256>",
  "scenario_sha256": "<same as freeze>",
  "set": "synthetic",
  "patch": "v01",
  "engine_commit": "6536691da6d5f6b3810454b05938f1968756df29",
  "seed": 1,
  "max_ms": 30000
}
```

Runner must verify source checkout/binary independently, execute the pinned command with exactly the frozen inputs and seed, check engine exit status, capture stdout, and create the receipt from that run. Comparator checks byte hashes and exact typed metadata agreement. A self-authored matching receipt is not a signature or proof of execution; a malicious actor controlling the trace and receipt can rehash both. Audit must retain independent provenance, freeze hash and receipt hash and rerun from the pinned binary. No hidden inputs or selection on holdout.

### Report

`tft.combat.comparison.a04.v1` includes source kind (declared, not authenticated), patch, engine, seed, hashes, coverage, first_divergence, mismatches, and matched_pairs. `numeric_fields_compared` counts attempted field checks for strict pairs and successful unordered assignments; unassigned groups do not count as compared. `numeric_fields_labelled` counts all known fields; unknown/excluded slots reported independently (nine candidate fields per label, including unlabelled non-applicable fields). `matched_events` counts complete matches; `missing_events`/`extra_events` are count differences, not claims about identity alignment. Outside-scope trace rows counted, not matched. Invalid reports return an error instead of partial metrics. A match requires no mismatches, exact scoped event count and at least one numerical comparison. It does not imply sufficient coverage for a gate. `real_fidelity` is always `not_established`: only independent audit may accept genuine real-video evidence. No stochastic distribution testing here (A24). A single observed match or post-hoc hash is not proof of equivalence.

Input documents/TSV limited to 64 MiB each; frame manifests <=14400 frames, ffprobe timeout 120s, unordered groups <=32 labels. Python process memory/time and media decoding still depend on input; do not use as an untrusted public service. No performance benchmark claim. No production wiring before A00/A03 approve the contracts.
