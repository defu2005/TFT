# Evidence-backed output contract (tft.vod.vision.v1)

Keep a run directory. Use JSON UTF-8, JSONL one object per line, integer microseconds. `report.json` is a manifest, not a replacement for the detailed timeline. The schema is in `report-schema.json`; the validator checks cross-file integrity. Never create placeholder observations with invented values to pass validation.

## Run layout

```
run/
  scan/source.json
  scan/frame_scan.jsonl
  scan/scan_status.json
  timeline.jsonl
  events.jsonl
  evidence/index.json
  evidence/...png
  report.json
```

Relative paths in report and evidence index are relative to run root. Evidence index is an array of objects with unique `id`, `frame_index`, `clip_us`, `image`, `crop_box_px` (actual original frame pixels, exclusive end). For a full frame use [0,0,width,height]. Preserve the raw cropped PNG; annotated sheets may supplement it. Use review manifests/unit evidence output to populate index; do not infer a frame index from the filename of an arbitrary screenshot. External atlas references can be described separately in `references_used`, but do not substitute for source-frame evidence.

## Timeline

One row per actual reviewed frame or explicitly requested frame. Record all requested fields independently; a row may contain multiple fields. Use frame index and clip_us from scan, not generated seconds. For 1 Hz snapshots select the first frame at/after the desired time and preserve actual PTS. For a per-frame export include every decoded frame (even if unreviewed); do not imply copied or estimated labels are direct observations. `scope.timeline_mode` is `per_frame`, `sampled` or `events_only`. Sampled mode describes how selected.

```json
{"frame_index":600,"clip_us":10000000,"view":"self","owner_id":"self","observations":[{"field":"self.gold","status":"observed","value":57,"evidence":["gold-f600"]},{"field":"unit.u7.stars","status":"inferred","value":2,"evidence":["badge-f600","body-f600","merge-f598"],"reason":"Persistent badge change and merge; calibrated same-unit scale corroborates"},{"field":"unit.u7.items.0.name","status":"ambiguous","value":null,"evidence":["item-f600"],"reason":"Two similar icons; no tooltip","candidates":["candidate A","candidate B"]}]}
```

Statuses: `observed` (directly readable/visible, includes verified visual label), `inferred` (derived value with evidence and rationale), `occluded`, `ambiguous`, `unreviewed`, `not_applicable`, `conflict`. Only observed/inferred carry non-null value. All others must use null and reason; candidates optional. Explicit observed empty shop slot `{"kind":"empty"}`; empty list only if known empty, never for missing data. Numerical zero is valid. Unknown unit name does not invalidate observed occupancy, badge, or item icon. Store each field separately. Preserve inferred states even when high confidence; do not silently promote to observed. Use `owner_id` for the view, use player-specific field paths for values of other players. `view` can be self/scout/combat/planner/carousel/augment/tooltip/loading/unknown.

## Events

One event row per visible transition or explicitly unresolved candidate. Example (illustrative, not data):

```json
{"event_id":"e1","type":"buy","status":"observed","onset_frame":600,"end_frame":600,"settled_frame":602,"clip_us":10000000,"owner_id":"self","actor_id":null,"evidence":["shop-f599","shop-f600","gold-f600"],"details":{"champion":"Qiyana","slot":2,"gold_before":59,"gold_after":57,"price":2},"reason":"Persistent card removal and matching gold delta"}
```

Use `observed`, `inferred`, `ambiguous` for events. `details` may include before/after state, unit IDs, source/destination hex, actor/target candidates, timing interval, windup/release/impact, and field-level statuses. Unresolved fields are null. For combat do not label cast damage causal unless confirmed; use separate damage_display. Onset is first visible evidence, not actual input time. `end_frame` inclusive, `settled_frame` optional/null, not earlier than end. Link related events by IDs where useful (drag+move, purchase+upgrade). Count linked consequences separately from user actions. Do not count ambiguous candidate as confirmed.

## Coverage

Report field-level counts over the actual requested population (all decoded frames, sampled snapshots, visible unit instances, labeled events, etc.). Define denominator precisely; never mix frames and units. Each coverage row has `field`, `population`, `total`, `observed`, `inferred`, `occluded`, `ambiguous`, `unreviewed`, `not_applicable`, `conflict`. Counts sum to total. Report all-frame observed coverage and visible/evaluable coverage separately; a visible denominator excludes only verified occlusions/not-applicable, not difficult or unreviewed frames. For non-frame populations, give method and count from actual review. Independent `accuracy`, `precision`, `recall` are null unless separately annotated; include test protocol and ground truth when measured. Coverage is not accuracy.

## Report manifest

`schema_version`: `tft.vod.vision.v1`. `source`, `scan`, `scan_status`, `timeline`, `events`, `evidence` are paths relative to run root. `scope`: `timeline_mode`, `review_method`, `semantic_review_scope`, `requested_fields`, `source_frame_count`, `decoded_frames` (not semantic count). `coverage`: list of counts. `benchmark`: actual measured times or null, named with `_seconds`; optional `method`, throughput, estimates explicitly marked. `limitations`: nonempty list documenting missing inputs, unresolved fields, assumptions, untested actions, and no independent truth. `references_used`: optional patch/source atlas provenance. Report `event_accuracy`/`field_accuracy` null without independent labels. The validator does not inspect visual semantics; manually audit evidence and conclusions before delivery.
