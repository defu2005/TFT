# A00 dependency and adapter map (Phase 1)

Contract v1.0 is published for independent audit; check `contracts/v1/contract.sha256` and the pinned commit. No worker code has been imported into the root build or registered as ready. `registry.cpp` inventories interfaces and rejects pending and legacy-only adapters for v1. `legacy.v01` remains runnable via the legacy API/CLI only.

| Order | Worker(s) | Interface / evidence | Required before wiring |
|---|---|---|---|
| 0 | A00 | `native_core`, C++ `contracts/v1/types.hpp`, five wire schemas | Original audit accepts pinned A00 SHA and freeze hash |
| 0 | A01, A02, A03 | Existing frames manifest, independent observation/label protocol, sealed holdout | Raw media provenance + verified PTS; unknowns preserved; no media in Git |
| 0 | A04 | Legacy comparator initially, v1 event/manifest reader after freeze | Independent falsification, fixed scope, trace/hash checks, no label adjustment |
| 0 | A05 | `tft.patch.v1`, concrete patch field definitions and validation | Pinned public/authorized sources, no unknown required input |
| 1 | A06 | `DamageInput` / `DamageResult` | Checked accounting, arithmetic, negative tests, evidence; no formula assumed here |
| 1 | A07 | `Cell`, CombatUnit grid dimensions/range | Geometry, targeting, movement and ties; evidence of rule candidates |
| 1 | A08 | `EventKey`, `Seed`, `Outcome` | Deterministic named streams, equal-time policy, cancellation, event budget |
| 1 | A09 | `CombatUnit`, `TraceEvent`, A08 scheduler | Attack/cast/projectile timing, mana, cancellations; rule version/config |
| 1 | A10 | Damage/health/trace, A08 scheduler | Effect life cycle and modifiers, trigger budget; no silent unsupported effects |
| 2 | A11 | `CombatAdapter`, A06-A10 primitives | Bounded ability DSL, schema/op coverage, accepted mocks then real primitives |
| 2 | A12-A15 | A05 immutable pack, A11 DSL, A10 effects | Per-ID support/evidence matrix; block unsupported in supported-mode |
| 3 | A16, A17 | `OwnPlayer`, `PoolRecord`, `LegalAction` | Atomic economy/shop transactions, conservation, patch rules |
| 3 | A18 | `LobbySnapshot`, `RoundState`, `CombatResult`, `ActionRequest` | A16/17 + accepted combat; mock first; ranking and timeout distinct |
| 3 | A19 | `PlayerObservation` and `LegalAction` | Private->public projection, timestamps, no hidden-state/noninterference leakage |
| 4 | A20 | `ActionRequest`, `StepResult`, observation | A16-A19, accepted combat; versioned batch/reward/checkpoint contract |
| 4 | A21, A22 | A20 accepted outputs and job manifests | G4/G5 credible fidelity, frozen eval, no hidden state; mock research allowed |
| All | A23, A24 | Independent baseline QA, fixed calibration/holdout, v1 trace | Do not use holdout for tuning; no post-hoc seed fit; report actual evidence |

## Integration protocol (Phase 2 only)

1. Obtain original auditor `PASS_SCOPE` with accepted worker commit SHA, exact scope, contract compatibility and reproduction commands; obtain user permission to integrate. A00 cannot self-approve. Verify fresh branch HEAD before writing, no force-push.
2. Inspect diff against worker's own base; accept only its owned module and approved artifacts. Request fixes from owner, not cross-module silent edits. Include explicit adapter registration, interface/version/hash, patch and unsupported-mechanic tests. If contract lacks required fields, issue versioned proposal for audit rather than inventing a private shared interface.
3. Integrate one accepted SHA at a time in dependency order; add only that module to root CMake explicitly. Keep separate build/test commands and exact legacy regression; run full native suite, schema tests, deterministic comparisons, sanitizer and independent QA after each. A00 may write adapter, not alter owner implementation.
4. Real validation remains separate: A03 controls sealed holdout; A24 fits only calibration; A04 compares approved trace scope. G1-G4 require independent video evidence. G5 needs validated eight-player environment and information masks. Synthetic success is not real-game fidelity.
5. Record integrated SHA, adapter version/contract hash, pass/fail/blocked and reproducible input hashes. Report failure to auditor/owner, do not merge master or mark ready based on a worker claim.
