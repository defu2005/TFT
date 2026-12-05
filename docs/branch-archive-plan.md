# Branch Archive & Consolidation Plan (Post-Wave 6A PR)

> [!IMPORTANT]
> **Read-Only Proposal Only:** Do NOT delete any remote branch or create remote tags until the `integration/monorepo-v2` → `master` Pull Request passes CodeRabbit + CI and receives explicit **Product Owner** approval.

## 1. Remote Branch Inventory (`152` remote branches on `origin`)

- **Protected / Active Branches (DO NOT archive or delete):**
  - `master` (default branch)
  - `integration/monorepo-v2` (unified monorepo integration branch)
  - `codex/ram-region-errors` (active Android RAM Snapshot Lab worktree)
- **Superseded / Stream Branches (`149` candidates after PR merge):**
  - `set19` / `hud` stream: `44` branches (superseded by Wave 2 `src/replay/`, `packages/hud-ocr/`, and `skills/tft-vod-vision/`)
  - `native` combat stream: `19` branches (`native-combat-engine` + Order-0 `A01, A02, A04, A05` already integrated; preserve or tag `A06–A24` until Gate `G1`–`G5` promotion!)
  - `rust` workspace stream: `17` branches (superseded by Wave 1 `rust/` workspace)
  - `windows` coach stream: `12` branches (superseded by Wave 3 `tools/windows-coach/` + `TFT Coach.pyw`)
  - `vod` pipeline stream: `7` branches (superseded by Wave 4 `tools/chat-worker/` + Wave 5 `scripts/evidence/`)
  - `other` historical branches: `50` branches

## 2. Safe Archival Sequence (After `master` Merge Approval)

1. **Tag key milestone commits before pruning** (`git tag -a archive/<branch> origin/<branch>`):
   - Keep `archive/native-a06-damage` .. `archive/native-a24-calibration` until all `A06–A24` modules are audited & promoted past `G1`–`G5`.
   - Keep `archive/ram-region-errors` matching `codex/ram-region-errors`.
2. **Close stale stacked PRs (`#72–#81`)** once their unified functionality lands in `master`.
3. **Prune superseded remote feature branches in batches** only after verifying every tag exists on `origin`.
