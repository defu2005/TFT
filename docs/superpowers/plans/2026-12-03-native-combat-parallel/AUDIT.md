# Original chat — Audit & Acceptance only
This is the controlling conversation's role; no production implementation, no integrating commits, no fixing other agents' code. All bug fixes go back to the owning child chat. A00 is integrator, not auditor. No self-certified success.

## Intake
- [ ] Require task ID, branch, base/head SHA, remote URL, scope, changed files, exact reproduction commands, pass/fail/skip counts, data source and hashes, patch, limitations, contract version, unresolved dependencies.
- [ ] Fetch remote commit/diff and inspect paths; reject scope creep, shared-file modifications, unrelated merges, hidden state leaks, media/credentials. If code is not accessible, BLOCKED.
- [ ] Verify tests independently: clean checkout or materialized pinned source, rerun command, record compiler/env/output. Review assertions and negative tests, unchanged baseline; do not infer from claims or use success on synthetic as real-world result.
- [ ] Confirm build and runtime integrity, deterministic hashes, sanitizer where available, no silent unsupported logic. Reproduce one failure or adversarial scenario if needed.
- [ ] Evidence gate: video hash, source rights, patch, original PTS, independently known starting stats, predeclared label scope, coverage, mismatch/unknown/excluded counts, frozen split, no post-hoc seed/tolerance. If unavailable, BLOCKED_REAL. Real gate only if genuine video and independently verified labels; zero unexplained deterministic differences within frozen observable scope, no universal exactness claim. For random outcomes use statistical tests declared beforehand.
- [ ] Benchmark: completed outcomes vs draws/timeouts/stalls, CPU/compiler, seed and input hash, throughput and memory; no claim improved if accuracy worsens or workload changed.
- [ ] Assign PASS_SCOPE / FAIL / BLOCKED / PREP_ONLY, separately gate G0-G5, record accepted commit SHA and scope. Only accepted commits may be integrated by A00 after coordinator permission. Re-audit integration commit and full regression.
- [ ] On FAIL, return exact reproduction and owner, expected vs actual, test required and minimum scope. Do not rewrite code yourself or adjust expected labels.
## Report template
Task | HEAD SHA | Scope | Test verification | Evidence | Perf | Decision | Corrective request.
For real evidence include n eligible, n compared, n mismatch, n unknown, n excluded and reason; separate calibration/holdout. For unverified claims label not established. For integration decision include accepted constituent SHAs, full regression results and no cross-workstream contamination.
