#pragma once

#include "contracts/v1/types.hpp"
#include "integration/registry.hpp"
#include <cstdint>

namespace tft::combat::a09 {

enum class ActionPhase : std::uint16_t {
    Invalid = 0,
    Idle = 1,
    Windup = 2,
    Recovery = 3,
    Casting = 4,
    Cancelled = 5,
    Unknown = 0xFFFF
};

static_assert(static_cast<std::uint16_t>(ActionPhase::Invalid) == 0);
static_assert(static_cast<std::uint16_t>(ActionPhase::Unknown) != 0);

struct TimingConfig {
    // Missing mechanics inputs (-1 / 0) MUST fail closed in valid_timing(), never invent defaults.
    tft::contracts::v1::TimeMs attack_period_ms{0};
    tft::contracts::v1::TimeMs windup_ms{-1};
    tft::contracts::v1::AmountMilli mana_cap_m{-1};
    tft::contracts::v1::AmountMilli mana_attack_m{-1};
    tft::contracts::v1::AmountMilli mana_hit_m{-1};
};

struct TimingState {
    ActionPhase phase{ActionPhase::Idle};
    tft::contracts::v1::TimeMs phase_end_ms{0};
    tft::contracts::v1::AmountMilli mana_m{0};
    bool mana_locked{false};
};

struct StepOutcome {
    ActionPhase next_phase{ActionPhase::Invalid};
    bool hit_released{false};
    bool cast_ready{false};
};

[[nodiscard]] tft::integration::AdapterSpec descriptor() noexcept;
[[nodiscard]] bool valid_timing(const TimingConfig& cfg) noexcept;
[[nodiscard]] tft::contracts::v1::AmountMilli gain_mana(
    const TimingConfig& cfg, TimingState& state, tft::contracts::v1::AmountMilli delta_m) noexcept;
[[nodiscard]] StepOutcome begin_attack(
    const TimingConfig& cfg, TimingState& state, tft::contracts::v1::TimeMs now_ms) noexcept;
[[nodiscard]] StepOutcome complete_windup(
    const TimingConfig& cfg, TimingState& state, tft::contracts::v1::TimeMs now_ms) noexcept;
void cancel_action(TimingState& state, tft::contracts::v1::TimeMs now_ms) noexcept;

}  // namespace tft::combat::a09
