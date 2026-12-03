#pragma once
#include "policy.hpp"

namespace a19::mock {
// Simulator-only synthetic contract. Never pass this to policy.
struct World {
    std::array<Own,seats> players{};
    std::array<int,catalog_size> true_pool{};
    std::array<int,seats> future_matches{};
    std::array<std::uint64_t,seats> hidden_rng{};
    std::uint64_t seed=0;
    bool operator==(const World&) const = default;
};
enum class GoldSignal { unknown, normal_visible_interest };
struct Sight {
    bool hp=false, level=false, can_scout=false, observe_scout=false;
    GoldSignal gold=GoldSignal::unknown;
};
struct View {
    int viewer=0;
    std::uint64_t episode=0;
    Tick now=0;
    Phase phase=Phase::planning;
    Rules rules{};
    std::array<Sight,seats> sight{};
};
// Previous must be a trusted output for the same viewer/episode, strictly older.
Observation project(const World&, const View&, const Observation* previous=nullptr);
}
