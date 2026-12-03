# A06: damage, shields and healing (candidate v1)

Scope: standalone C++20 standard-library-only module. Model ID
`a06.damage.candidate.v1`; no actual TFT patch is certified. Baseline reference
`6536691da6d5f6b3810454b05938f1968756df29` (`native-combat/src/main.cpp`).
Only the baseline positive/negative resistance formula and integer rounding
are inherited candidate assumptions. The new stage order, display rule, true
damage modifier eligibility, shield order and healing are local hypotheses,
not claims about Riot behavior. See HANDOFF.md for verification and blockers.

## Build

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j2
ctest --test-dir build --output-on-failure
```

CMake target `tft_damage`, header `tft_damage/damage.hpp`, namespace
`tft::damage`. C++20 and CMake >= 3.20. No external dependencies. Each CTest
case uses explicit runtime checks (not assert, which Release disables).

## Proposed local interface for A00 (not the shared contract)

`resolve(Hit, Target, span<const Amount> shields)` returns `DamageResult`;
`heal(Heal, Target)` returns `HealResult`. No mutation, global state or RNG.
Supply all constructor arguments and the shield sequence explicitly. Missing
or unobservable values must be rejected or represented upstream; zero means
known zero. Caller owns patch/version, event IDs, source/target identity,
critical eligibility and outcome, effect aggregation, shield identity,
application of returned deltas, deaths and scheduling. Inputs are not a
serialization protocol. Unknown damage kind and invalid numeric values throw
`invalid_argument`; checked multiplication throws `overflow_error` if needed.
Do not substitute arbitrary defaults to clear these errors.

Amounts are signed int64 milli-HP (1 HP = 1000); input amounts in [0,10^12],
max HP in [1,10^12], live HP in [1,max HP]. Both resistances are required in
[-10000,10000] integer points (even when not used by a particular operation).
Rates use basis points: crit factor [10000,100000], amplification factor
[0,100000] (10000 = neutral), reduction [0,10000] (0 = neutral). Bounds are
implementation safeguards, not TFT game caps. No revive or hit-on-dead policy:
both are explicitly rejected. Shields are general-purpose, nonnegative,
ordered by caller; type-specific shields, expiration, stacking and healing
conversion must be resolved by the effect runtime. No automatic lifesteal.

## Candidate stage trace

For nonnegative x, `R(x,n,d)` is x*n/d rounded to nearest integer, ties up.
The product is checked against INT64_MAX before multiplying; rounding uses
quotient/remainder, not a potentially overflowing addition. For resistance r,
use R(x,100,100+r) when r>=0, else R(x,100-2*r,100-r). Physical uses armor,
magic uses MR, true bypasses resistance only. Crit applies if caller says
critical; no per-kind eligibility assumption is hardcoded. General amp and
reduction affect all kinds in this candidate. No floating point or implicit
saturation of a malformed input. The configured maxima bound the largest
resistance product to 2.01e18 and the reduction product below 2e18, so valid
inputs cannot overflow int64. HP arithmetic is bounded by max HP; total shield
absorption cannot exceed the mitigated amount (no sum of all shield capacities).

Stages: raw -> crit -> amplification -> resistance -> reduction -> shield
absorption in input order -> HP loss -> overkill. Each ratio rounds separately.
`displayed_candidate_hp` is whole-HP half-up rounding of mitigated damage
before shield/overkill; it is NOT a measured popup. `hp_delta_mhp` is signed
(after-before), `hp_loss_mhp` is nonnegative. The vector of `ShieldDelta`
records before/absorbed/after for every input layer, including untouched ones.
Heal: raw -> amplification -> reduction -> clamp to missing HP -> overheal;
no conversion of excess healing into shields. Stage results are the trace
interface; a serialization adapter belongs to A00. Per-hit shield vectors may
allocate; performance has not been benchmarked.

Hand-derived synthetic examples (all numbers milli-HP except popup candidate):

| Case | Raw | Crit | Amp | Resist | Mitigated | Popup HP | Absorbed | HP before | HP after | Overkill |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 AD / 100 armor / 20 shield | 100000 | 100000 | 100000 | 50000 | 50000 | 50 | 20000 | 70000 | 40000 | 0 |
| 100 raw / crit 1.5 / amp 1.2 / 50 armor / 25% reduction | 100000 | 150000 | 180000 | 120000 | 90000 | 90 | 0 | 200000 | 110000 | 0 |
| 100 raw / 10 shield / 30 HP | 100000 | 100000 | 100000 | 100000 | 100000 | 100 | 10000 | 30000 | 0 | 60000 |

The above are candidate predictions; the tests independently assert these
stages or relevant fields. For healing 50000 into HP 70000/100000, effective
50000 = HP gain 30000 + overheal 20000. Damage conservation is mitigated =
absorbed + HP loss + overkill. Tests cover these identities and exact repeatability.
Legacy adapter: baseline `raw_mhp` is AFTER crit; use `after_crit_mhp` for
that legacy field, not the new `raw_mhp`. Baseline `damage_mhp` maps to
`mitigated_mhp` with neutral amp/reduction; `shield_mhp` maps to `absorbed_mhp`.
The existing baseline CLI was not changed or independently rerun.

## Required real experiments (all pending)

Pin one verified patch via A05 and use authorized clips with independently
known initial values, visible source/target, unambiguous hits, original frame
PTS and hashes (A01/A03). A03 freezes scope/labels and sealed holdout before
comparison; A04 compares, A24 calibrates only on calibration split. Never
infer exact HP from a bar or equate damage popup with HP loss. Unknowns stay
unknown. No post-hoc tolerance, order or seed adjustment. Initial proposed G1
pilot: >=30 eligible visible hits across >=10 independent combats, as in plan.

- Physical and magic: same known raw input, vary one resistance through
  0, positive and negative cases if feasible. Record displayed damage and
  independently measurable HP change; test positive/negative formula.
- Critical and rounding: separate known crit/noncrit hits, choose observable
  small and fractional cases to distinguish rounding rules, include odd
  denominators. Crit eligibility/probability is scheduler/ability scope.
- Amp/reduction: isolate each modifier then combine; select a discriminating
  case where different rounding/order predicts different visible outcomes.
- True: vary armor/MR, then isolate damage reduction/amp; do not assume
  true damage ignores all modifiers. Record exact visible inputs.
- Shields and overkill: known single shield, then distinct shield layers
  with identifiable remaining amounts or subsequent probes; compare popup,
  shield loss and HP loss separately. If layer order is unobservable, mark
  it non-identifiable. Lethal hit with lower HP than damage tests overkill.
- Healing: isolated known heal into injured vs nearly full target, with
  healing amp and reduction separately and together. Record HP gain and
  visible heal popup; do not infer unobservable overheal from text alone.

Every eligible deterministic mismatch is a failure within its frozen scope;
report coverage and unknown/excluded counts. Current status: 0 real events
compared, G1/G2/G3 blocked pending footage/patch/labels. No exact game claim.
