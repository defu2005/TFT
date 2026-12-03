# Handoff: A10 effects

- Branch: `codex/native-a10-effects`; base master `013450a6d57ad766401660e6999fa92f99cceb42`; native reference read-only `6536691da6d5f6b3810454b05938f1968756df29`.
- Date: 2026-12-03; agent: A10; status: PASS_SCOPE (standalone synthetic implementation only, pending independent audit). No merge/PR. No background jobs.
- Ownership: `native-combat/modules/effects/**` only. Central claims read, not changed. No shared interfaces or other modules changed.
- Local API: `a10.effects.v0.1`, header-only C++20. `README.md` is integration proposal and interaction inventory, not a frozen A00 contract.

## Tests / ledger

- RED: compiled API-only empty behavior against 14 independent synthetic tests; CTest 0/14 pass, all 14 expected behavior assertions/rejections failed (exit 8, 0.03 s).
- GREEN: same 14 tests passed (0.04 s). Separate self-review added dynamic roster, explicit erasure/immunity query and configurable same-time tie and expiry boundary; 2 new behavioral tests failed on stubs, signed rounding regression passed; completed implementation and reran all.
- Release GCC 14.2.0, CMake 3.31.6: `cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j2 && ctest --test-dir build --output-on-failure` -> 17 passed, 0 failed, 0 skipped, 0.05 s.
- Debug Clang 17.0.0, ASan+UBSan: `cmake -S . -B build-sanitize -DCMAKE_BUILD_TYPE=Debug -DCMAKE_CXX_COMPILER=clang++ -DCMAKE_CXX_FLAGS='-fsanitize=address,undefined -fno-omit-frame-pointer' && cmake --build build-sanitize -j2 && ctest --test-dir build-sanitize --output-on-failure` -> 17 passed, 0 failed, 0 skipped, 0.19 s; no sanitizer diagnostics reported.
- Test case names: expiry_boundary, stack_cap, refresh_replace, source_cleanup, cc_immunity, trigger_cycle_budget, modifier_order, periodic_order, trigger_roles, hooks, invalid_input, overflow, bounded_advance, deterministic_properties (81 cap/duration combinations, two roster permutations), explicit_cleanup, ordering_options, signed_rounding.
- Data kind: synthetic hand-derived integer cases in `tests/test_effects.cpp`. No RNG used; no patch assigned. No external data rights required. Real evidence: eligible 0, compared 0, mismatches/unknown/excluded not assessed; no divergence claimed. No performance benchmark; test durations are not throughput.
- Environment blocker: local GitHub DNS resolution fails. Isolated local module (not a full checkout/worktree), GitHub connector used for remote branch/commit. No root master suites or native baseline tests rerun; no shared code touched. Independent reviewer/subagent tool unavailable; performed author self-review only. Auditor must independently verify pinned commit, scope, tests and assumptions.

## Decisions / remaining work

Finite shared stack lifetime, per-source key, explicit refresh/replace semantics, bounded FIFO trigger cascade, two modifier orders, two key orders and last-tick policies, two immunity policies. Periodic and trigger intents intentionally delegate HP and scheduler effects to A06/A08. These are hypotheses, not Riot evidence. No dynamic roster insertion/resurrection, arbitrary proc condition, full stat list or content DSL. See README for rationale, limitations and integration guidance.

Dependencies: A00 canonical types/version, A08 scheduler/tie ordering, A06 damage/shield/heal, A09 CC enforcement, A05 patch inventory, A01-A04/A24 real evidence and calibration. Do not integrate before audit acceptance. No real video available for A10 in this scope; G2/G3/G4 remain NOT_RUN for effects. No change to any central file. Audit request: rerun 17 cases and inspect overflow/budget/expiry and API mapping; confirm ownership and no hidden-state dependency. Any integration adapter should share budget across downstream events and resolve numeric intents in chronological order, not treat returned intents as already applied HP changes.
