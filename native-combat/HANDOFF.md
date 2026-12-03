# Handoff: native-combat-engine

Branch: `codex/native-combat-engine`; parent master `013450a6d57ad766401660e6999fa92f99cceb42`. Workstream directory only: `native-combat/`. Date 2026-12-03. Status: initial milestone, G1 real video blocked. No PR or merge. No background job running. The coordinator's central claims file was read, not edited. Rust compiler unavailable in this session; selected C++20/GCC for measurable local performance. No dependency on current Python/JS engine.

Local verification (GCC 14.2, CMake 3.31.6, Python 3.13.5, FFmpeg):

- `cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j2`: success.
- `python3 -m unittest discover -s tests -v`: 15 passed, including deterministic seed, damage/armor/shield, crit, mana, move, invalid input, exact/mismatch evidence, synthetic opt-in and synthetic 5-frame PTS extraction.
- `build/combat fixtures/synthetic-duel.tsv 1 30000` + comparator with `--allow-synthetic`: 2/2 selected hits, 10 numeric fields, 8 unlabelled slots, zero differences; independent hand-computed labels. Not real footage.
- `build/combat fixtures/synthetic-7v7.tsv 42 30000 100000`: 100,000 synthetic 7v7 runs, 44,933,630 events, 2.22537 s, 44,936 runs/s, 85,485 timeouts/draws, 9,362 team0 wins, 5,153 team1 wins; digest 4949411515823176025. One thread, no trace, simplified combat; not a full game or representative game outcome. Serial ordering bias is not resolved.
- Debug AddressSanitizer + UndefinedBehaviorSanitizer: same 7v7 input, 1,000 runs, exit 0, no sanitizer diagnostics.

Blocker: no authorized real combat video with independently readable starting stats and annotations available in this session; the real gate is not run. Request one short clip of an isolated melee/ranged auto-attack case for a pinned patch, then add real label fixtures and iterate. The repository hygiene policy prohibits committing videos or bulk frames; store checksums and small permitted anonymized label data instead. Full roster, abilities, traits/items/augments, events and cross-patch data are not implemented yet. See README for specific G1-G5 requirements and known candidate assumptions. No other workstreams were modified.
