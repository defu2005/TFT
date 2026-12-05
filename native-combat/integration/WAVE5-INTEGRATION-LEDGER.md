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
