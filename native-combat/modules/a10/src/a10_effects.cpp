#include "a10_effects.hpp"

namespace tft::combat::a10 {

tft::integration::AdapterSpec descriptor() noexcept {
    return {
        "combat.v1",
        "A10",
        "CombatInput",
        "CombatResult / TraceEvent",
        tft::integration::AdapterState::pending_audit,
    };
}

}  // namespace tft::combat::a10
