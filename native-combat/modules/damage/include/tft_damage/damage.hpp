#pragma once
#include <cstdint>
#include <span>
#include <vector>

namespace tft::damage {
using Amount = std::int64_t;
using Rate = std::int64_t;
inline constexpr Amount max_input_mhp = 1'000'000'000'000;
inline constexpr Rate one_bp = 10'000;
inline constexpr char model_version[] = "a06.damage.candidate.v1";
enum class Kind { physical, magic, true_damage };

// No default values for required inputs: caller must resolve unknowns first.
struct Hit {
    Kind kind;
    Amount raw_mhp;
    bool critical;
    Rate crit_factor_bp, amp_factor_bp, reduction_bp;
    constexpr Hit(Kind k, Amount raw, bool crit, Rate multiplier, Rate amp, Rate reduction)
        : kind(k), raw_mhp(raw), critical(crit), crit_factor_bp(multiplier),
          amp_factor_bp(amp), reduction_bp(reduction) {}
};
struct Target {
    Amount hp_mhp, max_hp_mhp;
    std::int64_t armor, mr;
    constexpr Target(Amount hp, Amount max_hp, std::int64_t a, std::int64_t m)
        : hp_mhp(hp), max_hp_mhp(max_hp), armor(a), mr(m) {}
};
struct ShieldDelta {
    Amount before_mhp, absorbed_mhp, after_mhp;
    bool operator==(const ShieldDelta&) const = default;
};
struct DamageResult {
    Amount raw_mhp{}, after_crit_mhp{}, after_amp_mhp{}, after_resistance_mhp{};
    Amount mitigated_mhp{}, displayed_candidate_hp{}, absorbed_mhp{}, overkill_mhp{};
    Amount hp_before_mhp{}, hp_after_mhp{}, hp_loss_mhp{}, hp_delta_mhp{};
    std::vector<ShieldDelta> shields;
    bool operator==(const DamageResult&) const = default;
};
struct Heal {
    Amount raw_mhp;
    Rate amp_factor_bp, reduction_bp;
    constexpr Heal(Amount raw, Rate amp, Rate reduction)
        : raw_mhp(raw), amp_factor_bp(amp), reduction_bp(reduction) {}
};
struct HealResult {
    Amount raw_mhp{}, after_amp_mhp{}, effective_mhp{}, overheal_mhp{};
    Amount hp_before_mhp{}, hp_after_mhp{}, hp_delta_mhp{};
    bool operator==(const HealResult&) const = default;
};
// Pure, deterministic, no RNG or mutation of caller state. Shields in caller order.
DamageResult resolve(const Hit&, const Target&, std::span<const Amount> shields);
HealResult heal(const Heal&, const Target&);
} // namespace tft::damage
