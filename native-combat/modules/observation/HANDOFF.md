# Handoff: A19 / D002-06-FALLBACK

Date: 2026-12-03. Assigned branch: `codex/native-a19-observation`. Status: PREP_ONLY candidate, pending independent audit; no self-acceptance. Scope: `native-combat/modules/observation/**` only.

## Provenance and fallback

Git HTTPS DNS blocked in previous turn. Chief authorized connector fallback. Pinned master `013450a6d57ad766401660e6999fa92f99cceb42` tree `32f230b291bce79691ecca693fd1fe54b9b3476c`; native baseline `6536691da6d5f6b3810454b05938f1968756df29` tree `27b55613f1d9965f3a276462bc91d18e3e74b10b`. Read AGENTS and all nine docs/agents Markdown files, plus all eleven native baseline files. Connector base64 bytes were hashed as Git blobs and matched pinned recursive trees (21/21). All 21 exact local copies independently matched `git hash-object`, were made read-only, and rechecked after tests. Scratch is a reference subset, not a full checkout. Reference manifest SHA256: `5c57e6a15f9afdefaa92cd0b94ccffae220c542691c44c4fef7dda10154d2801`.

Before publication: master unchanged, exact assigned ref and owned path on master both returned 404; repo metadata reported push=true. Central claims table only contained an example; ownership is the explicit coordinator assignment, not a newly edited claim. No other branch or shared contract modified. No full-repo test or production merge.

## Results (synthetic, mock schema v1)

GCC 14.2.0, CMake 3.31.6. Release tests built before implementation against throwing RED stubs: CTest exit 8, 0 passed / 12 failed / 0 skipped, 0.02s. Replaced stubs only after RED. Release GREEN: 12 passed / 0 failed / 0 skipped, 0.03s. Debug ASan+UBSan (leak detection, halt on UB): 12 passed / 0 failed / 0 skipped, 0.10s, no sanitizer diagnostics. Commands in README. Test files unchanged from RED through GREEN; SHA256:

- `tests/observation_tests.cpp`: `289d0452d699e8eaeef2c112e6fcf78a33464562e2d15f4241a35d77a1fbb73c`
- `tests/policy_api.cpp`: `5fb8205ecdd3754b49cd9a6f8a3b5d52206b990b46c0e4664964ba43fd124256`

Fixed test-generator seed 0xA19, 256 hidden mutations preserving visible input and history. All observation/mask values compared; visible gold-band/own-gold positive controls differ. Negative tests cover hidden invalid opponent fields, visible invalid inputs, history identity/time/future timestamps, no shop/seed fields, pool inconsistency, full bench/board and disabled phases. No real evidence: eligible/compared/mismatch/unknown/excluded = 0/0/0/0/0; first divergence N/A. Patch unknown; synthetic fixtures authored here, no external game data/media. No throughput benchmark or strength claim.

## Dependencies / open questions

A00: frozen observation schema, public provenance, serialization and action contract; A18: observable phase/tick/episode, scout availability and per-viewer capture, truthful own state; A16/A17 for actual action semantics and nominal catalog rules; A15 for verified augment-specific gold signal and capacity exceptions. No dependency required for this independent mock. Do not wire until Chief assigns adapters. Verify current patch's visibility/interest markers; star-copy and conservative mask exceptions are synthetic hypotheses. Policy and critic are separate types/build targets, not sandboxed process isolation. No timing-side-channel or formal proof; rerun leakage tests on actual encoder, batching and adapters before RL. Previous observations must be trusted; public IDs/config cannot encode hidden facts.

## Audit request

Verify published parent/tree and scope, rerun README commands and review mock trust boundary. Do not infer TFT fidelity or production integration. No background processes. No claims.md edit, force push, PR or merge.
