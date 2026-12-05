# Android RAM Snapshot Workbench (`labs/ram-workbench`)

Read-only offline snapshot inspection lab (anchored on `codex/ram-region-errors`).

## Boundaries
- Strictly offline snapshot analysis; never injects inputs, modifies game memory, or bypasses anti-cheat protections.
- Normalized exports target [`contracts/observation-v1/game-observation-v1.md`](../../contracts/observation-v1/game-observation-v1.md) with `unknown != 0` preserved.
- Raw memory dumps and snapshots must stay outside Git (use `TFT-Evidence/` on Google Drive with manifest SHA-256 tracking if promoted).
