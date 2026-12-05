# Native Combat Wave 5 Integration Ledger (Order-0 Evidence Layer)

This ledger tracks independent audit status and pinned source commits integrated on `integration/monorepo-v2` per [`DEPENDENCIES.md`](DEPENDENCIES.md).

## 1. Frozen A00 Baseline Verification
- **Contract Bundle (`contracts/v1/`):** Untouched relative to `origin/codex/native-combat-engine` (`git diff` empty).
- **Bundle Hash (`contracts/v1/contract.sha256`):** `aea5530d5b12c05c394cf5eea4892753c2f5a52865f0c7347e7f56d0b2000d4a` (enforced with LF line endings via `.gitattributes`, verified via `python native-combat/integration/contract_hash.py --verify`).

## 2. Order-0 Evidence Modules Integrated (`native-combat/modules/`)

| Module | Worker Branch | Exact Source Commit SHA | Local / CI Verification |
|---|---|---|---|
| `modules/media/` | `origin/codex/native-a01-media` | `f0cf03339db5835825b24e722f6ae32a317a7fdc` | `14/14` unit & timestamp regression tests PASS (`ffmpeg` + stdlib) |
| `modules/vision/` | `origin/codex/native-a02-vision` | `13b4e6c3d348fe6c1b494d9a3acfa5a0e178625a` | Checked out intact; vision runtime tests require `opencv-python` (`cv2`) |
| *(labels)* | `origin/codex/native-a03-labels` | `013450a6d57ad766401660e6999fa92f99cceb42` | No `native-combat/modules/` files present on branch |
| `modules/comparator/` | `origin/codex/native-a04-comparator` | `8da62af38940553551b658ea1e2ac4f5e3db70f6` | `27/27` strict comparator tests PASS (stdlib only) |
| `modules/patch-data/` | `origin/codex/native-a05-patch-data` | `ec2a8864d7140b13186522efa9e3c51f12a3ce12` | Checked out intact (`repro/` scripts + receipts); `0` `test_*.py` unittest files |

## 3. Gate Status (`G0` -> `G5`)

- **`G0` (Synthetic V0.1 & Contract Baseline):** **PASS** (`native_core`, `combat`, `contract_tests`, `test_native.py` 100% pass).
- **`G1` (Real Auto-Attack Holdout Video):** **BLOCKED** — awaiting authorized Set 19 holdout video footage under Google Drive `TFT-Evidence/holdout-sealed/` (`1Oivt02HmBXE4fBcX3w4NrrCp45gvio78`). Synthetic tests never substitute for `G1`.
- **`G2–G5` (`A06–A24` Combat Mechanics, Economy, Lobby, Self-Play):** **INTENTIONALLY DEFERRED (NOT WIRED)** — root `CMakeLists.txt` and `integration/registry.cpp` remain untouched until independent real-footage validation passes `G1`.

## 4. Order-1 Pre-Integration Audit (A06–A10, Gated Behind G1)

Pre-audit prepared via OmniRoute `tft-sopen-architect` (`gemini-4-hydrogen-xhigh`) against branch diffs from `013450a6d57ad766401660e6999fa92f99cceb42` / `6536691da6d5f6b3810454b05938f1968756df29` and cross-checked with [`DEPENDENCIES.md`](DEPENDENCIES.md):

| Module | Source Branch & SHA | Files Added | Contract Dependencies ([`DEPENDENCIES.md`](DEPENDENCIES.md)) | Key Risks / Blockers | Status |
|---|---|---|---|---|---|
| **A06** (`damage`) | `origin/codex/native-a06-damage`<br>`dc8390252032167e1ec5a1d5c09138ff3cb010ff` | 7 files (+470) | `DamageInput` / `DamageResult` (A00 owns canonical v1 contract) | `BLOCKED_REAL`; unverified shield order, true-damage eligibility, healing, and no certified TFT patch | **DEFERRED** |
| **A07** (`movement`) | `origin/codex/native-a07-movement`<br>`b7dc26882e052b72468383ebb17d48f6f8730c9d` | 7 files (+360) | `Cell`, `CombatUnit` grid dimensions/range; blocked on A00 + A08 freeze | Synthetic 14/14 only (`0` real clips); 7x8 parity, tie-break, reservation timing unverified | **DEFERRED** |
| **A08** (`scheduler`) | `origin/codex/native-a08-scheduler`<br>`cf84755b7abf8c3aba19c066efe1b2ccdabe4d60` | 6 files (+448) | `EventKey`, `Seed`, `Outcome` (header-only candidate) | Synthetic 10/10 only (`0` real clips); equal-time order, cancellation on death, SplitMix64 streams unverified | **DEFERRED** |
| **A09** (`timing`) | `origin/codex/native-a09-timing`<br>`db59098fee348248003363038c520359241ff592` | 7 files (+325) | `CombatUnit`, `TraceEvent`, A08 scheduler + verified patch provenance | Self-review only (`0` real clips); mana lock, durations, local event ordering unverified | **DEFERRED** |
| **A10** (`effects`) | `origin/codex/native-a10-effects`<br>`792ef0c13cf9febc7a9208825bf7a6dc256f75d` | 6 files (+547) | Damage/health/trace + A08 scheduler + A06 intents | Pending independent audit (`0` real clips); stacking, refresh/replace, CC immunity unverified | **DEFERRED** |

- **Explicit Non-Wiring Confirmation:** Root `CMakeLists.txt` and `integration/registry.cpp` remain untouched. None of `A06–A10` may be wired until **Gate `G1`** passes on authorized Set 19 holdout footage and independent per-module review completes.

