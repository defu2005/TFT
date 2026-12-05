# A05-R2-NEW-SUITE (standalone synthetic, not the historical 32)

Base 0dfb2baec5706c32a568c3cd7e3f044e581cd4df. Original patch_data.py and both negative receipts unchanged. No production patch pack, no wiring, no acceptance. Python 3.13.5 tested; stdlib only (Python >=3.11 for hashlib.file_digest).

## Reproduce
From native-combat/modules/patch-data:

```sh
sha256sum -c repro/frozen-inputs.sha256
python3 -m unittest discover -s tests -v
# expected exit 1 on this pinned validator: 2 failures, not a green suite
python3 repro/opt_in_false.py
# expected exit 1 on this pinned validator
work=$(mktemp -d)
python3 patch_data.py synthetic "$work/pack.json"
python3 patch_data.py validate "$work/pack.json"
python3 patch_data.py source-check "$work/pack.json" r2-source fixtures/r2-source.json
python3 patch_data.py coverage "$work/pack.json"
```

R2 uses a literal synthetic source, an independently specified local field/type registry, fixture builder, and frozen test assertions. Seven separate unittest methods per required field (39 x 7 = 273); 75 additional contract tests; 348 discovered and executed. No skip/expectedFailure. One test includes five malformed JSON number subtests; these are not counted as five separate tests. Results in repro/r2-test.log and repro/r2-exit.txt; original inputs were hashed before first execution and rechecked unchanged after. Source fixture hash in frozen-inputs is bound by synthetic.py source metadata and verified against actual bytes. Schema-r2.json is a declarative module-local spec, not a standard JSON Schema validator. Coverage refers to field templates, not all real TFT entities or mechanics.

## Findings (do not fix in this task)
Two failures: require_field accepts allow_synthetic='false' or allow_candidate='false' because nonempty strings are truthy. Both return cost=1 from synthetic data despite no boolean consent. repro/opt_in_false.py proves both with no mock. Proposed separate change: reject non-bool flag values at API boundary (both flags), and gate on explicit True; test True/False and all nonboolean values (strings, int, None, containers) in a separately assigned fix. Do not weaken frozen tests; rerun this suite plus separate fix regressions. Until fixed and independently reviewed, no consumer integration. This is a fail-closed expectation frozen before execution, not a claim that a historical test covered it.

Other limits: no historical test/fixture recovery, no complete production roster or patch provenance. Rights and source metadata are assertions; source-check verifies bytes not semantic rights or authenticity. Source hashes are untrusted unless pinned externally. MAPPING-R2.md assesses A00 schema differences, not compatibility or wiring. Existing negative receipts remain authoritative for A00/A03. No other branches changed; no merge or self-acceptance.
