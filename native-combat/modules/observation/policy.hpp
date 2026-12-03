#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace a19 {
inline constexpr int seats=8, board_slots=28, bench_slots=9, shop_slots=5;
inline constexpr int slots=board_slots+bench_slots, catalog_size=8;
using Tick=std::uint64_t;
using Gold=std::int64_t;
enum class Phase { planning, combat, finished };
struct Unit {
    int champion=1, stars=1;
    std::array<int,3> items{}; // 0 is an observed empty item slot, not unknown
    bool operator==(const Unit&) const = default;
};
struct Formation {
    std::array<std::optional<Unit>,board_slots> board{};
    std::array<std::optional<Unit>,bench_slots> bench{};
    std::array<int,catalog_size> traits{};
    bool operator==(const Formation&) const = default;
};
struct Offer {
    int champion=1, price=1;
    bool operator==(const Offer&) const = default;
};
struct Own {
    Gold gold=0;
    int hp=100, level=1, xp=0;
    bool shop_locked=false;
    Formation formation{};
    std::array<std::optional<Offer>,shop_slots> shop{};
    bool operator==(const Own&) const = default;
};
template<class T> struct Timed {
    T value{};
    Tick at=0;
    bool operator==(const Timed&) const = default;
};
struct GoldBand {
    Gold lower=0;
    std::optional<Gold> upper{}; // absent upper means unbounded, not unknown band
    bool operator==(const GoldBand&) const = default;
};
struct Opponent {
    bool can_scout=false;
    std::optional<Timed<int>> hp, level;
    std::optional<Timed<GoldBand>> gold_band;
    std::optional<Timed<Formation>> scout;
    bool operator==(const Opponent&) const = default;
};
struct Rules {
    int roll_cost=2, xp_cost=4, max_level=10;
    std::array<std::optional<int>,catalog_size> nominal_pool{};
    bool operator==(const Rules&) const = default;
};
struct PoolEstimate {
    int observed_copies=0;
    std::optional<int> nominal_minus_observed;
    bool operator==(const PoolEstimate&) const = default;
};
struct Observation {
    static constexpr int schema_version=1;
    int viewer=0;
    std::uint64_t episode=0; // public caller-assigned ID, never RNG-derived
    Tick now=0;
    Phase phase=Phase::planning;
    Rules rules{};
    Own own{};
    std::array<Opponent,seats> opponents{}; // own seat is always empty
    std::array<PoolEstimate,catalog_size> pool{};
    bool operator==(const Observation&) const = default;
};
struct ActionMask {
    bool wait=true, roll=false, xp=false, toggle_lock=false;
    std::array<bool,shop_slots> buy{};
    std::array<bool,slots> sell{};
    std::array<std::array<bool,slots>,slots> move{};
    std::array<bool,seats> scout{};
    bool operator==(const ActionMask&) const = default;
};
// Board indices 0..27; bench indices 28..36. No hidden/global inputs.
ActionMask legal_mask(const Observation& observation);
}
