# Long-VOD Determinism & Standardization (`tft-vod-vision` `0.3.1`)

Use this specification whenever analyzing long TFT Set 19 VODs in ChatGPT Web (`GPT-6.2 Sol Extra High`), `tools/chat-worker/chat_worker.py`, or OmniRoute `tft-sopen-vision`:

1. **Fixed Stage-Window Chunking:**
   - Partition long matches into deterministic non-overlapping core windows `[core_start_ns, core_end_ns)` (`60s`–`90s`, e.g., Stage 2, Stage 3, Stage 4, Stage 5+), with `3s` visual context overlap at each boundary (`clip_start_ns <= core_start_ns < core_end_ns <= clip_end_ns`).
   - Keep semantic contact sheets/packets `<= 24` frames per turn so Code Interpreter tool reads stay bounded per session.
   - Always carry explicit `video_sha256` and `job_id` in each bundle manifest.

2. **Canonical Set 19 Lexicon & Tie-Breakers:**
   - Resolve every champion identifier against [`references/set19-lexicon.json`](set19-lexicon.json) (`id`, `name`, `riotId`); flag unmapped strings rather than guessing.
   - Sort `timeline`, `events`, and `boundary_candidates` in deterministic ascending order by `(pts_ns, frame, kind)`.
   - Never coerce missing or occluded `gold`, `level`, or `price` (`status != "observed"`) to `0` — emit `null` / `unknown`.

3. **Mandatory In-Session Code Interpreter Gate:**
   Before emitting the final JSON response for a VOD chunk:
   ```bash
   python scripts/canonicalize_vod_output.py run/raw.json --out run/canonical.json --strict
   python scripts/validate_report.py run/report.json --root run
   python scripts/audit_bundle.py run
   ```

4. **ChatGPT Web promotion gate**

   Validate every independent output for the same VOD window. Each run must include `coverage`, `timeline`, `events`, and `boundary_candidates`. Only promote after every strict canonicalization succeeds and the consistency checker returns `PROMOTE_CANONICAL`.

   ```bash
   python scripts/canonicalize_vod_output.py run-a/raw.json --out run-a/canonical.json --require-complete --strict
   python scripts/canonicalize_vod_output.py run-b/raw.json --out run-b/canonical.json --require-complete --strict
   python scripts/check_consistency.py run-a/canonical.json run-b/canonical.json --pts-tolerance-ms 100 --strict
   ```

   The checker compares every pair of supplied runs. It matches events of the same kind and timeline rows one-to-one in timestamp order within the inclusive PTS tolerance. It compares `gold`, `level`, `stage`, and `shop` exactly on matched timeline rows. Agreement is the fraction of comparisons that match, counting each event, unmatched timeline row, and compared timeline field once. For `NEEDS_RECHECK`, review the reported validation errors or conflicts against the source frames before rerunning the gate.
