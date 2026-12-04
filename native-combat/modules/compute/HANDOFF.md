# A22 / D001-12 handoff

- STATUS: PREP_ONLY; agent ChatGPT; 2026-12-03.
- Branch: `codex/native-a22-compute`; master base `013450a6d57ad766401660e6999fa92f99cceb42`; native baseline `6536691da6d5f6b3810454b05938f1968756df29` read-only. HEAD: commit containing this handoff (use git rev-parse HEAD).
- Owned files: only `native-combat/modules/compute/`. No edits to claims, shared build, engine, other branches, or production. No PR/merge or background process.
- Read master AGENTS and requested docs/agents files, plan design, pinned README/HANDOFF/main.cpp/tests and three fixtures, existing queue README/CHATGPT/CLI and sample manifest/job/runner. Claims table has only example; A22 assignment grants local scope. Container git network DNS failed; GitHub connector used for repo reads and branch operations. Tests run in isolated local source directory, not a cloned full worktree. No dedicated Superpowers tool available; manual TDD and fresh verification.

## Verification

`cd native-combat/modules/compute && python3 -m unittest discover -s tests -v`

- RED before implementation: 1 collection error (`ModuleNotFoundError: runner`), exit 1. Additional RED: 12 tests, 1 failure (`test_adapter_size_limit`), exit 1.
- GREEN after 64 KiB guard: Python 3.13.5, 12 passed / 0 failed / 0 skipped, 0.107 s, exit 0. Includes all six required tests and six additional tests: adapter roundtrip/size, retries, invalid/boundary, manifest/unknown, two-worker ordering. Source SHA-256 runner `08ef8e1f356840b77929523c2e9b336f38bd8118b1de5bd1eb151900d4f1e6d4`; tests `bdae1d417f26e0c1468092d1160ac43d1580093c93f5b75d1c5e93e34c61092a`.
- `python3 runner.py`: 17 accepted, 15 fake completed, 2 fake simulated timeouts, zero missing/failed shards; input/manifest/result hashes in README. The forced expired lease was retried. No performance benchmark, no actual parallel scaling, no C++ execution.

DATA_KIND synthetic; PATCH synthetic-v1 (not Riot); SOURCE_RIGHTS self-authored synthetic bytes, no third-party footage. REAL_EVIDENCE: eligible 0, compared 0, mismatch/unknown/excluded/first divergence not applicable. No claim of game fidelity or strength.

## Dependencies and risk

Local contract `tft.native-compute.mock.v1`, fake `sha256-fake-v1`. A00 frozen contracts and a real pinned engine runner remain dependencies; existing Compute Queue economy verification is not compatible with native payload. Remote compute, real wall-clock leases, cross-process coordination, crash-durable transactional receipt store, artifact storage, native reducer and authentication are not implemented. Hashes are integrity checks, not proof that a worker computed correctly. Explicit single-coordinator checkpoint semantics, finite fake seed cap and legacy 64 KiB summary guard are design choices. Native baseline's multi-run digest mixes a local run index: do not XOR shard summaries as if it were a shard-independent per-seed digest. Need per-seed canonical result contract or a proven composable reducer. Audit: review lease fencing, retry bounds, checkpoint durability, adapter schema and coverage before any authorized integration. See README for reproducibility.
