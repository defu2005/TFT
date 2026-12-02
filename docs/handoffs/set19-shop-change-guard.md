# Set 19 shop change guard handoff

Branch: `codex/set19-shop-change-guard`, based on `codex/set19-realtime-replay` at `ded9fbd`.

## Build and replay

Install the stable Rust toolchain, then install the existing Node dependencies with `npm ci`. The replay also needs Python 3, Pillow, FFmpeg, FFprobe, and Tesseract, as before.

```bash
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
node scripts/replay-set19-hud.js --video /path/to/clip.mp4 \
  --profile scripts/hud-campaign/un33d-2946880569-1080p.json \
  --config src/data/fixtures/set19-live-roll/config.json \
  --planning-clip --assume-bench-space --stride 15 > hud-replay-4hz.jsonl
```

For 10 Hz on a 60 fps source, use `--stride 6`. The Rust detector decodes the source at its original frame cadence and starts one long-lived process per clip. `shopChange` records contain the source PTS, shop version, changed slot, and detection time. Its paired `invalidate` record contains that PTS and `emittedAtMs`, the time the replay actually wrote the withdrawal. OCR results carry the version determined from their source PTS; `staleOcrDropped` records explain rejected results.

## Verification on this cloud machine

- Rust unit tests: 2 passed. The synthetic stationary case toggles a small cursor/glow patch for 8 frames with 0 false detections; a persistent change confined to one shop slot is detected on its second frame.
- Version gate regression: 1 passed. OCR captured before a change and returned after detection is rejected; a sample captured after the change is accepted.
- Synthetic FFmpeg integration: 120 frames at 60 fps. A two-pulse cursor/glow segment produced 0 false change events (0 potential false invalidations); the intended change in slot 3 started at PTS 1000 and produced 1 event at PTS 1017 (17 ms detection delay, time base 1/1000). The blank synthetic HUD had no active suggestion, so it does not measure withdrawal latency. Rust process wall time on a separate 10,000-frame protocol run was 0.0196 s (0.0116 s user, 0.0077 s system).
- `npm test`: 211 passed, 0 failed.
- `python3 -m unittest discover -s scripts -p 'test_set19_hud.py' -v`: 2 passed.
- Release build and `py_compile` passed.

## VOD benchmark status

The source VOD clip for Twitch `2946880569` around 30:25 is not present in the Cloud workspace. The original Cloud checkout also contained no MP4/MKV files. Therefore no same-clip before/after comparison was run at 4 Hz or 10 Hz, and no transaction-label scoring was performed here. Pending measurements: late stale suggestions, PTS-to-withdrawal latency, real-clip false invalidations, OCR samples dropped, and Rust CPU during full replay. The synthetic counts above are regression checks, not estimates of real-game false-positive rate. The existing VOD transaction labels remain in `src/data/fixtures/set19-live-roll/input.json` for replay scoring when the clip is supplied.

The image threshold is currently fixed at 38% of a slot's 16×16 grayscale samples changing by at least 28 levels, with mean absolute change at least 20, sustained across two source frames. It catches a full-slot refresh in the synthetic case and ignores small pointer/glow patches; varied in-game effects and compression still need VOD validation.
