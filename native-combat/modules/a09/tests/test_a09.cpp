#include "a09_timing.hpp"

#include <limits>

#define TFT_EXPECT(cond) \
    do {                 \
        if (!(cond)) {   \
            return __LINE__; \
        }                \
    } while (false)

int main() {
    using namespace tft::combat::a09;

    constexpr TimingConfig missing{};
    TFT_EXPECT(!valid_timing(missing));
    TimingState uninit{};
    TFT_EXPECT(begin_attack(missing, uninit, 0).next_phase == ActionPhase::Invalid);

    constexpr TimingConfig cfg{1000, 250, 20000, 10000, 5000};
    TFT_EXPECT(valid_timing(cfg));

    TimingState bad_mana{};
    bad_mana.mana_m = std::numeric_limits<tft::contracts::v1::AmountMilli>::min();
    TFT_EXPECT(gain_mana(cfg, bad_mana, 10000) == bad_mana.mana_m);

    TimingState st{};
    const auto s1 = begin_attack(cfg, st, 0);
    TFT_EXPECT(s1.next_phase == ActionPhase::Windup);
    TFT_EXPECT(st.phase_end_ms == 250);

    const auto early = complete_windup(cfg, st, 200);
    TFT_EXPECT(!early.hit_released && early.next_phase == ActionPhase::Windup);

    const auto hit1 = complete_windup(cfg, st, 250);
    TFT_EXPECT(hit1.hit_released && !hit1.cast_ready && st.mana_m == 10000);
    TFT_EXPECT(hit1.next_phase == ActionPhase::Recovery && st.phase_end_ms == 1000);

    // Recovery must reject early restart and allow restart right at phase_end_ms (1000).
    TFT_EXPECT(begin_attack(cfg, st, 999).next_phase == ActionPhase::Recovery);
    TFT_EXPECT(begin_attack(cfg, st, 1000).next_phase == ActionPhase::Windup);
    TFT_EXPECT(st.phase_end_ms == 1250);

    // Reject starts whose windup deadline exceeds max_combat_ms without mutating state.
    TimingState near_end{};
    TFT_EXPECT(begin_attack(cfg, near_end, tft::contracts::v1::max_combat_ms - 100).next_phase
        == ActionPhase::Invalid);
    TFT_EXPECT(near_end.phase == ActionPhase::Idle);

    st.mana_locked = true;
    TFT_EXPECT(gain_mana(cfg, st, 10000) == 10000);
    st.mana_locked = false;
    TFT_EXPECT(gain_mana(cfg, st, 10000) == 20000);

    cancel_action(st, 1250);
    TFT_EXPECT(st.phase == ActionPhase::Cancelled);
    const auto s2 = begin_attack(cfg, st, 1300);
    TFT_EXPECT(s2.next_phase == ActionPhase::Windup);
    const auto hit2 = complete_windup(cfg, st, 1550);
    TFT_EXPECT(hit2.cast_ready && hit2.next_phase == ActionPhase::Casting);
    return 0;
}
