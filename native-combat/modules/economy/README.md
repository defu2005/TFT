# A16: standalone economy prototype

Contract: `a16-local-v1`. PREP_ONLY; synthetic candidate mechanics, not verified TFT rules. The test fixture `config()` in tests.cpp is synthetic-a16-v1. No integration with native combat, shop, pool, lobby, observation, or production code.

## Build

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j2
ctest --test-dir build --output-on-failure
cmake -S . -B build-san -DCMAKE_BUILD_TYPE=Debug -DA16_SANITIZE=ON
cmake --build build-san -j2
ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 ctest --test-dir build-san --output-on-failure
```

C++20, CMake >=3.20, standard library only. Sanitizer option requires GCC or Clang.

## Local transaction contract

`transact(config, state, action)` takes one player's known simulation state and an explicit typed action. It validates config and state, copies state, applies and validates the candidate, then commits via noexcept move assignment. Failure returns a typed error and no receipt, leaving all fields (including IDs, inventory, gold and XP) unchanged. Allocation exceptions propagate before commit; no cross-module transaction or concurrent-access guarantee. A successful receipt contains signed gold delta and interest/streak components (other income components are explicit config). Unit IDs are player-local, monotonically allocated; item instances have unique IDs across inventory and equipped items. Dense bench/board lists model count capacity, not cells or swaps.

Candidate rules:

- Income: floor(pre-income gold / interest_step), capped at interest_cap + supplied nonnegative bonus. Base income, win gold, win/loss streak thresholds are configurable. Streak changes before streak bonus; reset clears streak. Unknown actual rules are not inferred.
- XP: buy positive integer bundles at configured cost and XP; progress within level, cross multiple thresholds, expand board cap. Reject excess XP at max level; no clamping or partial purchase. Passive XP not implemented.
- Buy: caller must validate/consume an external shop offer; A16 never owns or queries shop/pool. Cost and per-star sell values are declared optional amounts; nullopt is unknown and rejects the affected action. Explicit zero is valid. Star-1 purchase can combine three copies across board and bench, cascading to star 3. Prefer board survivor then smallest ID. All items stay with survivor; reject if item capacity exceeded. Full bench may accept a purchase if immediate combination frees space. Sell returns configured gold and all equipped items to inventory, or rejects atomically if inventory full.
- Move: bench/board transfer with target cap, no same-zone move. Equip: known inventory item, eligible champion, equippable flag and item capacity. Unequip only when config allows; no recipe, consumable execution, grant, special augment effects, position or combat phase gating.
- Checked nonnegative int64 arithmetic for gold/XP, checked uint64 ID allocation, explicit invalid enum rejection, unknown rule vs zero, unique IDs, valid level/XP/capacity, no pending triples below max star. A typed config is trusted input: adapter must reject missing actual numeric values, never default unknown to zero. No random choice or hidden opponent state input.

Local conservation: valid buy adds exactly one base copy, valid sell removes 1/3/9 copies, combine preserves base-copy count and item identity, move/equip/unequip preserve copies and items, all non-money actions preserve gold. Shared pool conservation and cross-module transaction atomicity are explicitly outside this guarantee.

## Dependencies / integration questions

A05 must supply versioned, provenance-checked actual patch rules (interest, streak, XP, cap, cost/sell, item/augment mechanics). A00 owns final shared contract and adapter; do not change this local header into a shared contract. A17 owns external shop/pool validation and offer consumption/return; must coordinate atomic commit across pool + player. A18 owns round/phase sequencing and passive XP/income triggers. A19 owns observation mask and action legality exposure. Prototype accepts no hidden state but is not a lobby noninterference proof. No production wiring or real evidence claimed.
