# TFT Coach — Canonical Contracts (`contracts/`)

Single Source of Truth for data, observation, and simulation schemas across Node.js, Rust, Python, and C++20.

## Contract Index

| Domain | Path | Source Origin | Scope |
|---|---|---|---|
| **Observation V1** | [`observation-v1/game-observation-v1.md`](observation-v1/game-observation-v1.md) | `codex/data-first-foundation` | Versioned offline/live player-visible state (`tft.observation.v1`) |
| **Combat V1 (A00)** | [`combat-v1/README.md`](combat-v1/README.md) ([`contract.sha256`](combat-v1/contract.sha256)) | `codex/native-combat-engine` | C++20 combat, trace, lobby, patch, and observation JSON schemas + `types.hpp` |
| **VOD Input V1** | [`vod-input-v1/tft.vod.input.v1.schema.json`](vod-input-v1/tft.vod.input.v1.schema.json) | `codex/vod-chatgpt-benchmark` | Frame/PTS-indexed VOD labeling and coverage contract |

## Non-Negotiable Invariants

1. **`unknown != 0`:** Missing, occluded, or unverified `gold`, `level`, `price`, or shop slots must preserve explicit unknown/null status and trigger safe abstention rather than silent coercion to `0`.
2. **Synthetic vs. Real Separation:** `synthetic` and `fixture` evidence must never be merged into or reported as `real` / `verified` TFT match accuracy.
3. **Read-Only Player Boundary:** All contracts represent player-observable or authorized offline evidence only—never hidden server state, automated client inputs, or anti-cheat bypasses.
4. **No Cross-PR SHA Pinning:** Downstream crates and packages in this monorepo must reference `contracts/` via local relative paths instead of pinning external branch commit SHAs.
