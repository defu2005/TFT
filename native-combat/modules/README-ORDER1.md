# Order-1 (`A06`–`A10`) Isolated Phase A Modules & Phase B Wiring Checklist

**Status:** Phase A isolated staging only (Gate G1 freeze active).
- Root [`native-combat/CMakeLists.txt`](../CMakeLists.txt), `native-combat/core/*`, `native-combat/integration/*`, `native-combat/contracts/v1/*`, and `native-combat/src/main.cpp` are **untouched** until `W10-01` records a real `holdout-sealed` Gate G1 `PASS` receipt (`>= 50` real VODs via `scripts/evidence/eval_gate_g1.py --strict-pass`).

## Modules

| Module | Path | Public Target | Responsibility |
|---|---|---|---|
| `a06` | `modules/a06/` | `tft_mod_a06` | Checked milli-HP damage, resistance, reduction, shield absorption, overkill accounting |
| `a07` | `modules/a07/` | `tft_mod_a07` | Odd-r hex distance & deterministic `(dist, row, col, unit_id)` target selection |
| `a08` | `modules/a08/` | `tft_mod_a08` | Caller-owned SplitMix64 PRNG substreams, portable Lemire sampling, bounded `EventKey` queue |
| `a09` | `modules/a09/` | `tft_mod_a09` | Attack/windup/cast fixed-ms FSM & mana accrual with lock/cancel handling |
| `a10` | `modules/a10/` | `tft_mod_a10` | Zero-allocation `FixedEffectTable` lifecycle & per-tick trigger budget guard |

## Standalone Phase A Verification (Per Module)

```bash
for mod in a06 a07 a08 a09 a10; do
  cmake -S "native-combat/modules/$mod" -B "/tmp/build-$mod" -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    -DCMAKE_CXX_FLAGS="-Werror -fsanitize=address,undefined -fno-omit-frame-pointer"
  cmake --build "/tmp/build-$mod" --parallel
  ctest --test-dir "/tmp/build-$mod" --output-on-failure
done
```

## Phase B Wiring Checklist (Execute ONLY After Real Gate G1 `PASS`)

1. Confirm independent auditor `PASS_SCOPE` on accepted worker commit SHA, explicit user permission to integrate, and signed real Gate G1 receipt (`>= 50` real `holdout-sealed` samples, `unknown_coercion == 0`, `decision == "PASS"`). A00 performs steps 2–5 only after user permission.
2. Run `python3 native-combat/integration/contract_hash.py --verify` (`OK`).
3. Apply the gated `TFT_ENABLE_ORDER1` block from [`docs/native-combat-a06-a15-readiness.md`](../../docs/native-combat-a06-a15-readiness.md#L70-L185) to `native-combat/CMakeLists.txt` with `TFT_ENABLE_ORDER1=OFF` default.
4. Register explicit bootstrap hooks in `src/main.cpp` and `integration/tests/contract_tests.cpp` only (preserve acyclic `native_core` DAG).
5. Verify Release + ASan/UBSan + `-DTFT_WARNINGS_AS_ERRORS=ON` across Linux, macOS, and Windows MSVC before flipping `damage.v1` / `combat.v1` out of `pending_audit`.
