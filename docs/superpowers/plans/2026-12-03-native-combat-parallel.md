# Native TFT Combat & Self-play Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build independently testable C++20 combat and macro modules with real-video acceptance gates, then an observation-limited eight-player self-play environment.
**Architecture:** Independent worker modules with explicit contracts, one integration owner, separate evidence and holdout custodian. The original chat is audit-only; each child chat executes one prompt. Integration requires audit acceptance.
**Tech Stack:** C++20, CMake >=3.20, Python >=3.11, FFmpeg/ffprobe; standard-library-first, optional ML dependency only with lock/version.
**Spec:** [Design](../specs/2026-12-03-native-combat-parallel-design.md). Pinned native baseline 6536691da6d5f6b3810454b05938f1968756df29.

## Global Constraints
- Follow repo agent rules; workers start from latest master; unmerged baseline read-only dependency; A00 owns the existing R&D branch. No merge to master, force push, shared-file conflicts, unapproved PR or paid jobs.
- All non-A00 writes within own module directory; all worker tests standalone; A00 freezes contracts before production wiring.
- No unauthorized access or private state; no media or credentials in Git. Authorized video with SHA256 and original PTS, pinned patch.
- Unknown != zero; candidate != verified. Preserve V0.1 CLI compatibility. Determinism and source provenance. Synthetic tests never real fidelity.
- Holdout locked by A03; A24 fits only calibration; audit scope and thresholds frozen before evaluation.

## Review Focus
- Same timestamp, lethal tie, cancelled projectile, timeout versus genuine draw (A08/A09/A23 tests).
- Occluded health bar, ambiguous popup, VFR timestamps, unknown/unsupported data (A01/A02/A03/A04/A05 tests).
- Damage overflow, rounding, shields, overkill and display mismatch (A06/A04 tests).
- Conservation across concurrent shop reservations and elimination, invalid action atomicity (A16/A17/A18 tests).
- Hidden state influence on policy and split contamination (A03/A19/A20/A21/A24 tests).

## Task dispatch table
NOW = start immediately, PREP = start independent research/mock now, do not wire until listed dependencies. Every prompt includes task-specific TDD assertions, test command, exact ownership, deliverables and handoff.
| ID | Prompt | Phase | Dependency | Branch |
|---|---|---|---|---|
| A00 | [Core architecture & integration](2026-12-03-native-combat-parallel/prompts/a00-core.md) | NOW | None; phase 2 only after audit accepts worker commits | codex/native-combat-engine |
| A01 | [Google Drive / video ingest / FFmpeg](2026-12-03-native-combat-parallel/prompts/a01-media.md) | NOW | Authorized clip needed for real gate | codex/native-a01-media |
| A02 | [Board tracking / HP / mana / damage OCR](2026-12-03-native-combat-parallel/prompts/a02-vision.md) | NOW | Real evaluation needs A01; prototype synthetic now | codex/native-a02-vision |
| A03 | [Independent ground truth and holdout custodian](2026-12-03-native-combat-parallel/prompts/a03-labels.md) | NOW | Real labeling needs A01; validator and protocol now | codex/native-a03-labels |
| A04 | [Independent trace comparator / falsification](2026-12-03-native-combat-parallel/prompts/a04-comparator.md) | NOW | Prototype against V0.1; adapter with A00/A03 later | codex/native-a04-comparator |
| A05 | [Patch data / sources / roster / schema](2026-12-03-native-combat-parallel/prompts/a05-patch-data.md) | NOW | Patch must be pinned to verified clip or user choice; no guessing | codex/native-a05-patch-data |
| A06 | [Damage / mitigation / shields / healing](2026-12-03-native-combat-parallel/prompts/a06-damage.md) | NOW | Independent candidate prototype; integration after A00 | codex/native-a06-damage |
| A07 | [Hex geometry / movement / targeting](2026-12-03-native-combat-parallel/prompts/a07-movement.md) | NOW | Independent candidate prototype; integration after A00 | codex/native-a07-movement |
| A08 | [Event queue / RNG / ordering / determinism](2026-12-03-native-combat-parallel/prompts/a08-scheduler.md) | NOW | Independent candidate prototype; integration after A00 | codex/native-a08-scheduler |
| A09 | [Mana / attack cadence / cast / projectiles](2026-12-03-native-combat-parallel/prompts/a09-timing.md) | NOW | Prototype independent; depends on A08 for wiring | codex/native-a09-timing |
| A10 | [Buffs / modifiers / statuses / triggers](2026-12-03-native-combat-parallel/prompts/a10-effects.md) | NOW | Prototype independent; wiring after A00/A08 | codex/native-a10-effects |
| A11 | [Data-driven ability runtime / DSL](2026-12-03-native-combat-parallel/prompts/a11-ability-runtime.md) | PREP | Prototype with mocks now; production needs A00/A06-A10 | codex/native-a11-ability-runtime |
| A12 | [Champion roster / abilities / star scaling](2026-12-03-native-combat-parallel/prompts/a12-champions.md) | PREP | Inventory now; implementation needs pinned A05 pack + A11 DSL | codex/native-a12-champions |
| A13 | [Items / artifacts / consumables / equipment](2026-12-03-native-combat-parallel/prompts/a13-items.md) | PREP | Inventory now; A05/A10/A11 needed for full implementation | codex/native-a13-items |
| A14 | [Traits / synergies / combat thresholds](2026-12-03-native-combat-parallel/prompts/a14-traits.md) | PREP | Inventory now; A05/A10/A11 for production | codex/native-a14-traits |
| A15 | [Augments / set mechanics / special rules](2026-12-03-native-combat-parallel/prompts/a15-augments.md) | PREP | Inventory now; A05, A11 and macro hooks for production | codex/native-a15-augments |
| A16 | [Economy / XP / buy / sell / bench](2026-12-03-native-combat-parallel/prompts/a16-economy.md) | NOW | Independent macro prototype; A05 pack for actual rules | codex/native-a16-economy |
| A17 | [Shared champion pool / shop / reroll RNG](2026-12-03-native-combat-parallel/prompts/a17-pool-shop.md) | NOW | Independent macro prototype; A05 pack for actual odds | codex/native-a17-pool-shop |
| A18 | [Round state machine / matching / ranking](2026-12-03-native-combat-parallel/prompts/a18-lobby.md) | NOW | Prototype with mock combat, needs A16/A17 and native engine to wire | codex/native-a18-lobby |
| A19 | [Player observation / scouting / hidden-state guard](2026-12-03-native-combat-parallel/prompts/a19-observation.md) | NOW | Independent prototype; full wiring with A00/A18 | codex/native-a19-observation |
| A20 | [Native simulator binding / batched RL environment](2026-12-03-native-combat-parallel/prompts/a20-env-bridge.md) | PREP | Mock API now; production requires A00/A16-A19 | codex/native-a20-env-bridge |
| A21 | [RL policy / league / evaluation](2026-12-03-native-combat-parallel/prompts/a21-selfplay.md) | PREP | Mock harness now; meaningful training only after A20 and engine fidelity gates | codex/native-a21-selfplay |
| A22 | [Distributed compute / task queue / reproducibility](2026-12-03-native-combat-parallel/prompts/a22-compute.md) | PREP | Design and local fake workers now; remote compute only explicitly provisioned | codex/native-a22-compute |
| A23 | [Independent benchmark / invariants / adversarial QA](2026-12-03-native-combat-parallel/prompts/a23-qa.md) | NOW | Can audit baseline now; integration audit after modules land | codex/native-a23-qa |
| A24 | [Mechanics discovery / fitting / statistical validation](2026-12-03-native-combat-parallel/prompts/a24-calibration.md) | PREP | Plan and synthetic falsification now; real calibration needs A01-A05 and accepted modules | codex/native-a24-calibration |

## Dependency gates and integration order
- [ ] W0: Assign A00 contract phase; A01-A05 evidence/data; A06-A10 primitives; A16-A19 macro/observation; A23 independent baseline QA. These 16 scopes can start independently. Launch remaining 9 PREP roles if resources permit; use only mocks/metadata until dependency gates pass.
- [ ] W1: A00 freezes core contracts, keeps V0.1 behavior; audit checks tests and contract before approving wiring. A01/A03 prove authorized raw video and labels; A04 strict comparator; A05 pin patch.
- [ ] W2: A00 integrates accepted A06-A10 primitives incrementally; A24 runs calibration; A03/audit runs sealed holdout. G1 auto-attacks, G2 broader events. Do not require full CV automation before manually labeling pilot.
- [ ] W3: A11 DSL then A12-A15 per-patch content; shard by disjoint IDs; repeat evidence checks. G3 coverage and G4 full combat.
- [ ] W4: A16/A17/A18/A19 integrate in dependency order with mock then accepted combat adapter; A20 native environment. Test observation mask including gold bands and hidden-state noninterference. A21/A22 mock experiments now, real training only after credible G4/G5. Independent A23 regression and performance.
- [ ] W5: A00 submits pinned integrated candidate; original audit session independently checks diff, hashes, tests, video scope, leakage, performance; returns PASS_SCOPE, FAIL, BLOCKED or PREP_ONLY. User decides merge; no automatic production merge.

## Audit protocol
Read [audit playbook](./2026-12-03-native-combat-parallel/AUDIT.md). Never trust a worker's prose report alone. Check immutable branch/commit and actual diff, execute test commands where possible, rerun independent cases; verify real evidence and compare coverage. Keep acceptance separate from integration permission. Audit-only chat never writes production fixes; issue specific corrective prompt to owner. If inability to rerun or obtain actual raw video, record BLOCKED or limited PASS_SCOPE, not a general PASS.

## Execution handoff
User opens one child chat per selected prompt, attaches/links the repo, copies its full prompt, and assigns its branch. If only 8 child sessions initially: A00, A01, A03, A04, A05, A06, A07, A23; start A02, A08-A10, A16-A19 next. Other workers can work on mock now. This plan proposes choices for review; no engine code, job or worker was launched by this planning branch.
