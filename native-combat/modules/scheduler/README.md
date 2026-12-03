# A08 scheduler / RNG (local candidate v1)

Standalone C++20 header-only library, namespace `tft::a08`, target `tft_a08`.
Not a frozen A00 contract, not Riot behavior, no real-video fidelity claim.
Reference baseline: `6536691da6d5f6b3810454b05938f1968756df29` (read only).
The baseline orders equal times by insertion sequence, initializes in unit-ID order,
cancels impacts on source/target death, uses a single SplitMix64 stream and conflates
unfinished outcomes with draws. These are hypotheses, not patch facts.

## Build and reproduce

Requires CMake >=3.20 and a C++20 compiler; only standard library. From this directory:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j2
ctest --test-dir build --output-on-failure
cmake -S . -B build-clang -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER=clang++
cmake --build build-clang -j2
ctest --test-dir build-clang --output-on-failure
mkdir -p scratch
build/scheduler_tests serialization > scratch/gcc.tsv
build-clang/scheduler_tests serialization > scratch/clang.tsv
cmp scratch/gcc.tsv scratch/clang.tsv
sha256sum scratch/gcc.tsv scratch/clang.tsv
cmake -S . -B build-san -DCMAKE_BUILD_TYPE=Debug -DCMAKE_CXX_COMPILER=clang++ -DCMAKE_CXX_FLAGS='-fsanitize=address,undefined -fno-omit-frame-pointer -fno-sanitize-recover=all'
cmake --build build-san -j2
ctest --test-dir build-san --output-on-failure
```

## Candidate API and semantics

- `Queue(Order, budget)` takes explicit positive cumulative pop budget. `schedule(time, phase, kind, actor, target, optional<Token>)` creates a monotonically increasing sequence number. `Time` is signed 64-bit nonnegative milliseconds; phases are unsigned 16-bit, actor/target unsigned 32-bit, sequence and generation unsigned 64-bit. Phase and ID mappings belong to caller. Validate external integers before narrowing. `checked_add` rejects negative/overflowing time offsets.
- Priority: time first; `fifo` ignores phase, `phase_ascending` sorts low phase first, `phase_descending` high first; all ties use insertion sequence. Once a time/phase has been popped, earlier phase/time cannot be scheduled (same phase allowed). This prevents retroactive execution; it does not establish Riot's phase order. The heap is O(log n) per push/pop.
- `token(slot)` captures current generation (initial zero), `cancel(slot)` increments it, `schedule` rejects old tokens, and `next` lazily drops queued stale tokens. Slots are caller-owned logical cancellation domains within a single queue. Tokens cannot be shared across queues; the caller must choose distinct slots for independent actions. Sequence and generation wrap are rejected. Only one cancellation token per event in v1; additional liveness/dependencies belong to the integration adapter.
- `next(deadline)` returns `Step{Stop::event, Event}` or a stop with no event: `drained` (no queued work), `timeout` (next queued time exceeds inclusive horizon), `budget` (budget exhausted with due work). Priority is empty > future > budget. Pop budget includes stale events; current time/phase advances on each pop, including stale. Timeout advances time to deadline when later than current time; a subsequent call with a larger deadline can resume. A budget is lifetime cumulative, never reset by extending deadline. `popped()` includes stale; `stale()` counts skipped tokens. Caller must stop on budget (and bound work produced in one handler; no queue memory cap). No threads, callbacks or wall clock inside queue.
- `apply_lethal_group` is a small policy primitive, NOT a damage engine. Caller provides same-time already-classified lethal impacts in intended order and vector of unit liveness. `Tie::serial` observes immediate deaths; `Tie::snapshot` checks initial group liveness before committing deaths. Projectile `persist` permits an already-launched projectile from a dead source to hit a live target; `cancel_on_source_death` requires source alive. Ordinary hit always needs live source and target; invalid group is rejected before mutation. No ability, shield, resurrection or cumulative damage logic. Caller must defer terminal outcome until a selected time group has been handled.
- `outcome(team0_alive, team1_alive, stop)` returns a team win or genuine mutual-elimination draw if a side is gone; with both alive distinguishes ongoing, stalled, timeout and budget exhaustion. Caller must aggregate liveness for full teams, not pass arbitrary single units.
- `Rng` is the baseline's unsigned SplitMix64 (known-answer test); unbiased bounded integer via rejection sampling; zero bound rejected. `RngBank` derives streams using `mix(root XOR (gamma*(domain+1)))` modulo 2^64. Domain IDs: crit=0, target=1, shop=2, effects=3. `next(domain)` and `bounded(domain,n)` consume only that domain's state. Reproducibility is for identical root seed, domain and draw order, not cryptographic/statistical independence or Riot RNG recovery. Add stable entity/substream allocation and replay metadata at A00 integration; do not expose seeds to player policy.
- `serialize(Event)` emits canonical ASCII TSV v1 with LF: `time_ms phase sequence kind actor target slot generation` (tab-separated); absent token is `-`/`-`, not zero. Uses `to_chars`, not object bytes or locale. Caller records order/tie/projectile policy, seed, model/patch/input hashes and full context separately. No checkpoint serializer/parser or shared trace-schema claim.

## Unknowns and real experiments

- Actual server tick/phase/order; whether same-time lethal events batch, which projectiles survive death, and whether a combat is terminated before all scheduled impacts resolve.
- Frame rate, animation/rendering latency, and hidden state can make apparent simultaneous hits ambiguous. Need independent patch-pinned video labels with known initial state and predeclared exact or interval scopes; if insufficient, report non-identifiable.
- True RNG algorithm, internal seed, coupling between effects are unknown; compare conditional distributions over independent observations, never search for a matching seed after the fact.
- A00 owns adapter/shared contract. A09 owns attack/cast timings and projectile creation, A06 owns damage arithmetic. Integration and real evidence gates G1-G5 not run here.
