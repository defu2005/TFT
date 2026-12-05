# A05-R3-OPTIN-FIX / F012 — candidate for audit

Base R2: 1fd943ea7c6bbbc1541246959613e83037626f57. Only production change: require_field in patch_data.py, two exact-bool checks at entry and two explicit `is True` gates. Defaults False unchanged. Reject all nonboolean values even when the permission would not be consulted. No changes to schema, provenance, other validation, fixtures, original tests or receipts. No coercion or implicit consent. Patch/build UNKNOWN, no real game data, no wiring, merge or self-acceptance.

## Reproduce
Python 3.13.5, standard library only. From module root:

```
sha256sum -c repro/artifacts.sha256
sha256sum -c repro/r3-frozen-tests.sha256
sha256sum -c repro/r3-artifacts.sha256
python3 -m unittest discover -s tests -v
python3 repro/opt_in_false.py
```

On the R3 candidate both test commands must exit 0. To reproduce R3 RED, use an isolated checkout of base R2, add the exact R3 test file and frozen expectation file, and run `python3 -m unittest discover -s tests -p test_r3_optin.py -v`. Expect 66 tests, 54 failures, exit 1. Do not overwrite the checked-in logs. `repro/frozen-inputs.sha256` refers to the R2 validator and must be checked on exact R2 snapshot, not R3; its validator hash intentionally differs after the fix. R2 RED manifest and all its files remain intact (the manifest does not include the changed validator except indirectly through frozen-inputs). The new manifest binds current validator and both revisions' evidence, excluding itself.

## Executed results
- Before edit: R2 frozen inputs and artifact manifest verified; R3 test and expectation hashes frozen. R3 alone: 66 executed, 12 passed, 54 failed, 0 errors/skips, 0.073s, exit 1.
- After minimal edit: unchanged R2 suite + R3: 414 executed (348 R2 + 66 R3), 414 passed, 0 failed/errors/skips, 8.161s, exit 0. R2's two original RED regressions now pass. Original reproducer: both rejected, 0/2 failed, exit 0.
- R3 tests: True, False, omitted defaults, integer (0, 1, -1), strings (empty, false, true), None, empty/nonempty list/dict, tuple, float; both active and irrelevant permission paths, and invalid type before the other permission's denial. Non-synthetic branch uses fictional in-memory metadata, not an actual TFT pack.
- All logged runs are local. Independent QA and production integration remain blocked. Historical 32 tests not recovered and not counted.

## Preservation
R2 Git blob tests/test_r2.py 5e59a79bbea75d941eb030895121b7df5236e71b; fixture 1c0067d5bb8477abf82257ff734ceafbd7a4d6b4; R2 RED manifest 04792c233a896eaa89d12a8c6bf5029a0fbf691d. Negative receipt A00 6991cc17224e2716b02adef66df2da49a18e3e64, A03 e65f1ae2a6ce0a5108dec952f2dccd13718a033b; preserve their original Git blobs. No change to coverage or mapping. Await Chief and independent audit.
