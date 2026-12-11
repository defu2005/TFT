# Handoff: gpt-distillation-pilot (GitHub sync and audit baseline)

- Branch: `codex/gpt-distillation-pilot`
- Code commit the tests ran on: `4c7420c95f` (merge of `origin/master` into `bea6bfb505`)
- This document's commit only adds two handoff files; it changes no code.
- Date: 2026-12-11
- Status: branch synced with GitHub; audit baseline recorded; open decisions listed below. Running processes: none.

## Goal

Let three agents audit and refactor the project from the repository alone, without depending on files that exist only on the development machine.

## Done

- Merged `origin/master` (no rebase, no force-push). The three master-only commits (`9f47161aa8`, `6d940fc4a2`, `feca8977ab`) touch only `compute-queue/vod-intake/queue.json`, which this branch does not change.
- Read-only checks: the committed evidence manifest records the live checkpoint hash (see below); no claim on origin/master covers the live-capture area. Before the commit, the staged diff is scanned for names, e-mail addresses, machine paths and key values.
- Test baseline on `4c7420c95f` (see "Test baseline").
- Wrote this handoff in English and Vietnamese.
- Found the clone-43 trainer and committed a sanitized copy to `tft-sim/scripts/clone17_eval.py` (machine paths replaced by `TFT_GOAT_SRC` and `TFT_M4_W6_GLOB`).

## Milestone status

| Milestone | Status |
|---|---|
| M0 Bookkeeping | partial: English copy of cloud package and section 6 of the English plan still to fix |
| M1 Baseline measurements | partial: six fields defined; a live match is recorded as machine-only evidence |
| M2 Vision layer | partial: branch A (offline) done; level prefix fix committed (`bea6bfb505`); levels 1 and 8–12 need real frames; forest free-reroll reference not built; forest loot not read |
| M3 Observation contract and mask | done (awaiting user confirmation); tft-sim 138 pass with the engine (see baseline) |
| M4 Brain v1 | partial: gate not passed (see measurements) |
| M5–M12 | not started |

## Measurements (n and 95% CI)

Tracked in the repository (file under `tft-sim/results/fixed/real/`):

| Measurement | Seeds | n | Diff (A − B) | 95% CI | Mean placement | Source |
|---|---|---|---|---|---|---|
| Null: v4 vs v4 | 160000–160999 | 1000 | −0.011 | [−0.118, +0.092] | 4.495 vs 4.505 | `play_v4_v4null.json` |
| Clone v4 vs teacher v4 | 160000–160999 | 1000 | −0.0305 | [−0.137, +0.075] | 4.485 vs 4.515 | `play_v4_clone_v4.json` |
| Clone v4 vs `scripted_policy` | 160000–160999 | 1000 | −2.2995 | [−2.385, −2.213] | 3.35 vs 5.65 | `play_v4_clone_scr.json` |

The checkpoint that produced the clone v4 rows (`clone_v4_seed0.pt`, written by `tft-sim/scripts/bc_v4.py`) is not on the development machine. The tracked result files are the only record of those rows; they cannot be re-run from this repository alone.

Reading: the clone ties its teacher (the CI contains 0). It beats the scripted bot by about 2.3 places. `scripted_policy` reads the full game state (`env._state`), so beating it alone is not a fair test of an AI player. `make_aug_rule` (teacher v4) is a hand-written rule on Set 17 content; whether it reads privileged state was not checked.

Machine-only (not in the repository; numbers from the M4 record in the local goal file):

| Measurement | Seeds | n | Result |
|---|---|---|---|
| Clone-43 (round-2 checkpoint) vs teacher v4 | 420000–420099 | 100 | A −0.165 [−0.528, +0.198] |
| Clone restricted to the 17 Live-confirmed actions vs teacher | 420000–420099 | 100 | B +3.735 [3.631, 3.839] (72 of 100 lobbies at the +4.0 ceiling) |
| Round 2, EQUIP restored alone (vs A) | 420000–420049 | 50 | +1.05 [0.42, 1.68] |
| Round 2, four groups restored together (vs A) | 420000–420049 | 50 | +0.03 [−0.30, 0.36] |

Reading: cutting to the 17 actions costs about 3.7 places in simulation (Set 17), and part of that gap is at the scoring ceiling. Restoring the four missing groups brings the student level with the 43-action clone. In simulation, action coverage, not training, is the gap.

Live match `452502f0` (machine-only run folder; no file in the repository):

- 3,685 frames, placement 5, audit not run (gateway key variable missing), outcome `completed_unaudited`.
- Planning gate passed on 1,044 of 3,685 frames (28%).
- Shop executed 25 of 167 proposals. Field placement: 0 of 233 proposals (blocked by `board_capacity_unverified` and `empty_hex_unverified`).
- After an augment choice (Max Build, free rerolls) at frame 2647, 1,037 frames followed with 4 passing the gate and 0 actions executed.
- Not an accuracy claim: these counts are not checked against hand labels.

## Live and simulator are different systems

- The Live checkpoint is `hud-shared-v1/hud-student-aggregated.npz`, SHA-256 `b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa`. The committed evidence manifest `manifests/evidence/m1-live-normal-checkpoint-pilot.json` records the same hash. It is distilled from a combined tool checkpoint by `tft-sim/scripts/distill_hud_student.py`. It is not the M4 clone.
- The simulator uses Set 17 (`collect_v4` calls `build_real("TFTSet17")`). The Live client plays Set 19 (`tft-sim/scripts/propose_hud_image.py` requires `set == 19`; profile `set19-1080p.json`). M5 (Set 19 rules) is not started, so Set 17 numbers do not transfer to Live.

## Artifacts that exist only on the development machine

These are not in git. Paths are described relative to the M4 working folder and the dashboard data folder, both outside the repository.

| Artifact | SHA-256 | Notes |
|---|---|---|
| Clone-43 round-2 checkpoint `clone43_ep40_seed0.pt` | `3dc6141c74e604739341686ba7488699f1bb7ef5349db14b6cb0979a7579a0a4` | 40 epochs on 358,188 training rows. Used for the seeds 420000+ results. Trainer: `tft-sim/scripts/clone17_eval.py` (sanitized copy of `reports/m4-tools/clone17_eval.py`): Adam lr 1e-3, batch 4096, seed 0, on the w6 files (not in the repository). |
| Clone v4 checkpoint `clone_v4_seed0.pt` | not located | Produced the tracked `play_v4_clone_*.json` rows. Written by `tft-sim/scripts/bc_v4.py` (line 31). Not present in any folder searched. |
| Collection set `collect_v4_150000_150003.npz` | not located in this pass | 8,863 rows, used for the agreement check (0.9804 per the M4 record). Hash not recorded. |
| Live HUD checkpoint `hud-student-aggregated.npz` | `b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa` | Distilled by `tft-sim/scripts/distill_hud_student.py`. Also recorded in the committed manifest. |
| `planning-reference.png` (ice arena, primary) | `9162f58b72777f694457b7df23a14ddb58db026ff3cbb6a9269f668e08c46324` | Crop from a captured Live frame. |
| `planning-reference-free-reroll.png` | `60652b3833c20b492daa2ac0a27bb5a8c2bfe8d2848142c70be23ed4d8762c6d` | Ice arena in the free-reroll state (the Reroll button costs 0 with a badge of 4). See the correction below. |
| `planning-reference-forest.png` (forest arena) | `22a61ee073028715a2919c1b168be183eb8f26fc1b06f51c015090f94e84bd6d` | Forest arena reference. |
| `empty-bench-reference.png` (ice bench) | `f3a87e1ceb6b7681a5cc872bfb696c9f813fdb44341a61b50e4b262cd872b1f5` | Ice bench reference. |
| `empty-bench-forest.png` | `22a61ee073028715a2919c1b168be183eb8f26fc1b06f51c015090f94e84bd6d` | Byte-identical to `planning-reference-forest.png`. |
| Engine `tft_goat` | checkout at `d5358e9` (outside the repository), plus the two tracked patches `tft-sim/patches/tft-goat-inventory.patch` and `tft-goat-shop-tier.patch` | Its working tree has uncommitted modifications, so the 138-pass result depends on that state. |

The reference PNGs show other players' display names in the game UI. They must not be committed. They stay outside the repository.

## Correction to commit 286f2545ba

Its message says it adds forest and free-reroll reference images. The file `planning-reference-free-reroll.png` is an ice-arena frame in the free-reroll state; it is not a forest reference. The forest free-reroll reference has not been built. All PNG references live outside the repository. The Live runner refuses to start when the primary planning reference is missing (`scripts/live_normal_runner.py`, lines 599–600), so a clone without the PNGs cannot run Live. The commit was already pushed and is not amended.

## Dangling references in committed files

These committed files point to `goal.md` or `reports/`, which are not on GitHub. Do not push those two items to fix them; record them instead. (Checked on HEAD, `git grep`.)

- `docs/technical-decisions.md` (lines 486, 506).
- `packages/local-vision/tests/fixtures/gold_digits/README.md` (lines 4, 20).
- `packages/local-vision/tft_local_vision/digit_reader.py` (line 390, a code comment).

`docs/handoffs/orchestrator-latest.md` has the same kind of reference only in its uncommitted section (see "Uncommitted state").

## Test baseline (code commit `4c7420c95f`)

Run in the branch worktree with `tft-sim-venv` (Python 3.15.2, pytest 9.2.0):

| Suite | Command | Result |
|---|---|---|
| Node engine, MCP, ingest | `npm test` | 318 pass, 0 fail |
| HUD OCR (script) | `python scripts/test_hud_ocr.py -v` | 23 run, OK, 5 skipped (need Tesseract and `TFT_SET18_ART_ZIP`) |
| HUD OCR (package) | `PYTHONPATH=. pytest -q tests` in `packages/hud-ocr` | 76 pass, 346 subtests |
| local-vision | `PYTHONPATH=. pytest -q tests` in `packages/local-vision` | 100 pass, 268 subtests |
| tft-sim, full | `PYTHONPATH="src;scripts;<engine>/src" pytest -q` in `tft-sim` | 138 pass, exit 0 |
| tft-sim, without the engine | `PYTHONPATH=src pytest -q --continue-on-collection-errors` | 119 pass, 4 skipped, 3 modules not collected |
| scripts | `pytest -q scripts/test_*.py` | 105 pass, 5 skipped, 1 fail |

Notes, recorded not hidden:

- tft-sim without the engine: `test_equip_mask_recipe.py` and `test_replay_tool_student.py` need the external `tft_goat` engine; `test_augment_teacher_cache.py` needs `scripts/` on the path. With the engine and `scripts/` on the path the full suite passes (138). The count matches the M3 record. The 129 figure in the M1 record is an older count and was not reproduced.
- scripts: `test_hud_window_capture.py::test_pinned_capture_does_not_switch_to_another_window` fails with `ModuleNotFoundError: win32gui`. The suite was run with the tft-sim venv, which lacks pywin32. Which interpreter the Live client uses was not confirmed in this pass.

## Uncommitted state (kept as it is)

- Modified tracked files, not committed: `docs/handoffs/orchestrator-latest.md` (about 32 added lines in sections dated 2026-12-10; these sections contain the `goal.md` and `reports/` references; authorship not established in this session) and `tft-sim/README.md` (four lines with footnotes that mark historical numbers).
- Untracked, held, not pushed: `goal.md`, `advisor-log.md`, `advisor-log-verbatim.md`, `goal-prompt.md`, `reports/` (including `reports/m2-tools/*.py` and result files), `research_notes/`. `grep.exe.stackdump` must never be added.

## Worktrees on this machine (observed read-only, not touched)

- `codex/ram-dynamic-integration` (tft-coach-ram-lab): 8 commits ahead of its upstream, not pushed.
- `master` (tft-coach-monorepo): 10 commits behind origin/master, 2 dirty files.
- `codex/ram-root-aware-reader` (tft-coach-mobile-ram): 10 dirty files.
- `codex/ram-root-reader-ui-refactor`: 8 dirty files.
- `codex/ram-region-errors` (tft-coach): 3 dirty files.
- tft-ram-lab: detached HEAD.

## Decisions (advisor, entry 114)

1. Audit base: the advisor decided that the three agents audit from `master` after it is fast-forwarded to this branch's head. Pushing `master` needs the user's approval. Before asking, the diff against `origin/master` was checked: it touches `package.json` and `.github/workflows/monorepo-ci.yml`. It touches no file on the hot-file list in `docs/agents/ownership.md` and no lockfile. If `master` is not moved, the agents audit read-only at a pinned SHA and do not refactor.
2. Claims: three lanes, shown below. Claim lines need the three agents' names and branches, so they are written only when the user names the agents. None is written yet.
3. Held commit: the advisor decided to keep it private. The one script behind the clone-43 numbers, `tft-sim/scripts/clone17_eval.py`, is committed in a sanitized form. Logs, JSONL files and result files stay on the machine.

| Lane | Scope | Notes |
|---|---|---|
| A, Live runner | `scripts/live_*.py`, `scripts/window-student.py` and their tests, `tools/project-dashboard/` | `window-student.py` imports `propose_hud_image` from `tft-sim/scripts/` (lines 675 and 974), so that file belongs to lane C. |
| B, vision layer | `packages/local-vision/`, `packages/hud-ocr/`, `scripts/hud*.py` | |
| C, simulator and brain | `tft-sim/` (including `propose_hud_image.py`, `hud_policy.py`, `clone17_eval.py`) | |
| Read only | `src/`, other `tools/`, `native-combat/`, `compute-queue/`, `contracts/`, `manifests/`, `docs/agents/` | `src/` has hot files. 263 remote branches are not merged into `master`. |

## Resume runbook

1. `git fetch origin && git status --short --branch && git log --oneline -5`
2. Read this file, then `docs/agents/verification.md`.
3. Run the baseline commands above before changing anything.

## Guardrails

- Do not push held files. Do not force-push. Do not rebase. Do not touch `master`, `docs/agents/`, `CLAUDE.md` or `claims.md`. Do not commit in other worktrees.
- Hygiene: no personal names, e-mail addresses, machine paths or key values in any committed document. Do not commit reference screenshots.
