#include "a09_timing.hpp"

#include <algorithm>

namespace tft::combat::a09 {

using namespace tft::contracts::v1;

tft::integration::AdapterSpec descriptor() noexcept {
    return {
        "combat.v1",
        "A09",
        "CombatInput",
        "CombatResult / TraceEvent",
        tft::integration::AdapterState::pending_audit,
    };
}

bool valid_timing(const TimingConfig& cfg) noexcept {
    return cfg.attack_period_ms >= 1
        && cfg.attack_period_ms <= max_combat_ms
        && cfg.windup_ms >= 0
        && cfg.windup_ms < cfg.attack_period_ms
        && cfg.mana_cap_m >= 0 && cfg.mana_cap_m <= max_amount
        && cfg.mana_attack_m >= 0 && cfg.mana_attack_m <= max_amount
        && cfg.mana_hit_m >= 0 && cfg.mana_hit_m <= max_amount;
}

AmountMilli gain_mana(const TimingConfig& cfg, TimingState& state, AmountMilli delta_m) noexcept {
    if (!valid_timing(cfg) || state.mana_locked || delta_m <= 0
        || state.mana_m < 0 || state.mana_m >= cfg.mana_cap_m) {
        return state.mana_m;
    }
    const AmountMilli headroom = cfg.mana_cap_m - state.mana_m;
    const AmountMilli added = std::min(delta_m, headroom);
    state.mana_m += added;
    return state.mana_m;
}

StepOutcome begin_attack(const TimingConfig& cfg, TimingState& state, TimeMs now_ms) noexcept {
    if (!valid_timing(cfg) || now_ms < 0 || now_ms > max_combat_ms
        || cfg.windup_ms > (max_combat_ms - now_ms)) {
        return {ActionPhase::Invalid, false, false};
    }
    if (state.phase == ActionPhase::Recovery) {
        if (now_ms < state.phase_end_ms) {
            return {ActionPhase::Recovery, false, false};
        }
        state.phase = ActionPhase::Idle;
    }
    if (state.phase != ActionPhase::Idle && state.phase != ActionPhase::Cancelled) {
        return {state.phase, false, false};
    }
    state.phase = ActionPhase::Windup;
    state.phase_end_ms = now_ms + cfg.windup_ms;
    return {ActionPhase::Windup, false, false};
}

StepOutcome complete_windup(const TimingConfig& cfg, TimingState& state, TimeMs now_ms) noexcept {
    if (!valid_timing(cfg) || now_ms < 0 || now_ms > max_combat_ms) {
        return {ActionPhase::Invalid, false, false};
    }
    if (state.phase != ActionPhase::Windup || now_ms < state.phase_end_ms) {
        return {state.phase, false, false};
    }
    static_cast<void>(gain_mana(cfg, state, cfg.mana_attack_m));
    const bool can_cast = cfg.mana_cap_m > 0 && state.mana_m >= cfg.mana_cap_m;
    if (can_cast) {
        state.phase = ActionPhase::Casting;
        state.phase_end_ms = now_ms;
        return {ActionPhase::Casting, true, true};
    }
    const TimeMs cooldown = cfg.attack_period_ms - cfg.windup_ms;
    state.phase = ActionPhase::Recovery;
    state.phase_end_ms = now_ms + cooldown;
    return {ActionPhase::Recovery, true, false};
}

void cancel_action(TimingState& state, TimeMs now_ms) noexcept {
    state.phase = ActionPhase::Cancelled;
    state.phase_end_ms = now_ms >= 0 ? now_ms : 0;
}

}  // namespace tft::combat::a09
