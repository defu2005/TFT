# TFT Swarm Factory

Core orchestration modules (`shard_planner.py`, `cloud_dispatcher.py`,
`gatekeeper.py`, `web_gateway_client.py`) use only the Python 3.11+ standard
library. `active_learning_labeler.py` lazily imports optional `Pillow` for sheet
packing, and `codex_vod_discovery.py` reuses helpers in `scripts/evidence/`.
Jobs write to distinct `swarm-inbox/<batch-id>/<job-id>.json` paths.
Synthetic workloads stay marked `synthetic`; VOD labels stay `real`. Missing HUD
values remain unknown (`null`), never zero. The tools reject any sealed holdout
reference.

## Plan a batch

```powershell
python tools/swarm-factory/shard_planner.py --mode sim-economy --batch-id sim-001 --out-dir scratch/sim-001
python tools/swarm-factory/shard_planner.py --mode vision-augment --batch-id vision-001 --shards 500 --out-dir scratch/vision-001
python tools/swarm-factory/shard_planner.py --mode vod-label-pack --batch-id vod-001 --source-manifest packs.json --out-dir scratch/vod-001
```

Without a VOD source manifest, deterministic placeholder packs are generated
and clearly marked `placeholder: true`. Supply a JSON pack list or a directory
of JSON manifests for real packs. VOD creates two independent blind jobs per
pack and emits ChatGPT Web prompts.

## Probe seats and dispatch

```powershell
python tools/swarm-factory/cloud_dispatcher.py --manifest scratch/sim-001/manifest.json --probe-envs
python tools/swarm-factory/cloud_dispatcher.py --manifest scratch/sim-001/manifest.json --wave-size 20 --branch master --dry-run
python tools/swarm-factory/cloud_dispatcher.py --manifest scratch/sim-001/manifest.json --wave-size 20 --branch master --inbox-dir scratch/inbox
python tools/swarm-factory/cloud_dispatcher.py --manifest scratch/sim-001/manifest.json --transport conpty-cloud --concurrency 50 --launch-timeout-s 45 --settle-s 10
```

The dispatcher rotates through `B1`–`B5` and `P1`–`P2`, uses each seat's
`~/.codex-seats/<SEAT>` `CODEX_HOME`, and pins `gpt-6-luna`. Use `--transport conpty-cloud`
on Windows to spawn up to `50` concurrent native ConPTY `codex --cloud` sessions cleanly
(bounded CLI timeout `<= 60s` and immediate ConPTY teardown so no idle sessions remain).

## ChatGPT Web Gateway client

```powershell
$env:GPT_WEB_GATEWAY_API_KEY = "<your-local-key>"
python tools/swarm-factory/web_gateway_client.py --health
python tools/swarm-factory/web_gateway_client.py --tools --search drive
python tools/swarm-factory/web_gateway_client.py --prompt "Verify repo" --thinking-mode extended --with-tools github,google_drive
``` Fleet state defaults
to `%LOCALAPPDATA%/tft-factory/fleet-state.json`, then
`$XDG_DATA_HOME/tft-factory/fleet-state.json`; override with `--state-file`.
The ledger defaults beside the manifest. Quota errors cool down that seat, and
the ledger is atomically saved after each wave.

## Collect and gate

```powershell
python tools/swarm-factory/cloud_dispatcher.py --manifest scratch/sim-001/manifest.json --ledger scratch/sim-001/dispatch_ledger.json --inbox-dir scratch/inbox --collect
python tools/swarm-factory/gatekeeper.py --manifest scratch/vod-001/manifest.json --inbox-dir scratch/inbox --out-dir scratch/vod-001/gated
```

Collection accepts only the expected receipt path and matching receipt identity.
Gatekeeping writes a gzip JSONL accepted bundle, a bounded summary receipt, and
a `tiebreak_queue.json` when dual-pass labels disagree or a pass is missing.
The bundle SHA-256 in the summary covers the compressed bundle bytes.

## High-Throughput VOD Discovery, Indexing & Active Learning

Split discovery from heavy media storage:

1. **Codex Cloud Metadata Discovery (`tools/swarm-factory/codex_vod_discovery.py`)**:
   - In Codex Cloud `TFT Workspace`, enable Agent Internet Access ONLY for the
     domain allowlist: `youtube.com`, `youtu.be`, `twitch.tv`, `gql.twitch.tv`,
     `ddragon.leagueoflegends.com`, `raw.communitydragon.org`.
   - Plan shards or run `--discover` (`yt-dlp --flat-playlist --skip-download`,
     zero video bytes stored) to emit deduplicated `tft.vod.intake.queue.v1` JSON.
2. **Colab Pro + Drive Indexer & Frame Packer (`scripts/evidence/drive_vod_indexer.py`)**:
   - Index multi-part Twitch/YouTube VODs already on Drive, resolve `set_id` +
     `patch_id` via `patch_registry.py`, smart-extract `1 fps` deduped frames, or
     download queues directly to mounted Drive (`--download-queue`).
3. **Active Learning Multi-Tab Labeler (`tools/swarm-factory/active_learning_labeler.py`)**:
   - Tier 0 `LocalVision` pre-scan -> Tier 1 `1x extra_high` over `1920x1080` 2x2
     JPEG sheets -> auto `3x` tie-break only on continuity or Tier-0 disagreement,
     spreading across `--endpoints` concurrently.
