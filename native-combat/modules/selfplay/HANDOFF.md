# A21 handoff - D001-12

- Status: PREP_ONLY (synthetic), no production integration or real strength claim.
- Branch: codex/native-a21-selfplay; master parent 013450a6d57ad766401660e6999fa92f99cceb42; read-only native reference 6536691da6d5f6b3810454b05938f1968756df29. Date: 2026-12-03.
- Repo rules/plan and native README/HANDOFF/main.cpp/tests/fixtures read via GitHub API. Local git network failed DNS; local isolated module tested, Git object transfer via API requires matching local blob SHA and lease-checked non-force update. Actual commit ID is the containing commit (git log -1 --format=%H -- native-combat/modules/selfplay).
- Owned files only: selfplay.py, tests/test_selfplay.py, trajectory.schema.json, README.md, HANDOFF.md, .gitignore. No shared contracts edited. No central claim edit. No other branches edited, PR, merge, paid resources or background job.

## Verification

Python 3.13.5, Linux x86_64, standard library; no global third-party dependencies. From this directory: `python3 -m unittest discover -s tests -v`. RED: import error ModuleNotFoundError (module absent; 1 loader error). GREEN: 8 passed, 0 failed, 0 skipped, 5.704 s, including all seven requested checks and rank/invalid inputs. Hidden-state test includes perturbing hidden targets and comparing observation/action/probability prefixes. `python3 selfplay.py` produces reproducible JSON log. No benchmark performed. No real evidence: eligible/compared/mismatch/unknown/excluded and first divergence N/A, patch null. Source: original synthetic only, no external footage or player records. No claim of TFT fidelity.

| Paired comparison | n | Mean delta | 95% Hoeffding CI |
|---|---:|---:|---|
| initial | 1024 | 0.246582 | [0.161701, 0.331463] |
| historical after 1024 episodes | 1024 | 0.004395 | [-0.080487, 0.089276] |
| teacher | 1024 | -0.002441 | [-0.087323, 0.082440] |
| self-null | 1024 | 0 | [-0.084881, 0.084881] |
| shifted vs initial | 1024 | 0.121582 | [0.036701, 0.206463] |

Training: 4096 episodes, 5 snapshots including initial. Toy cue correct 1019/1024. Fixed eval seed/opponent manifest; paired comparisons share RNG. No superiority claim when CI contains zero. Per-comparison CI conditional on independent seed sampling; no externally blinded holdout or multiple-testing correction. No use of eval for gradient or selection. No full league resume or adversarial Python sandbox. Perturbed score is a sensitivity probe only. JSON schema supplied; no external JSON Schema validation library run.

Hashes (SHA-256 of canonical JSON unless specified):
- train seed list: 26f4f7435c64b10cd46d5a309cc30bdd015ec5df296fc01b9313229a31a7c463
- eval seed list: 8c6c4cc42c81876a742893c758ca0a583a2afce968d6e6590b84c4d8a543972c
- eval opponent names: f273f35a5282331ab18ee27d07d49e5f16326bee9a70447dddba74d0bcd30eb1
- final checkpoint envelope: d4c745ef62567940ba10446960ce8b976c399151cf77192fa10e9256f086048d
- selfplay.py file bytes: bf8c5f100d08d5bb283659a26b5872a7019990e2a369109d52784cfc653eb853

## Dependencies / next audit

Local schema a21.mock.v1 is not A00 contract v1. A20 env bridge and A00 observation/action/seed/patch contracts, G4/G5 engine/lobby fidelity and sealed evaluation gates required for meaningful training. No TFT training authorized here. Need action IDs/masks and observation versions; episode reset, terminal vs timeout and rank semantics; independent opponent/eval seed manifests; engine/patch hash and explicit unknown features; noninterference and determinism gates. Test agent-only observation with indistinguishable hidden-state variants, per-seat memory reset, malformed masks and game invariant failures. Use distinct holdout for each model selection cycle; independently audit simulator reward exploitation and perturbation sensitivity before any strength claim. Auditor should verify exact tree scope and run the module tests in clean checkout; no self-acceptance or merge.
