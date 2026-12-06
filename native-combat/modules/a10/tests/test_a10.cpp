#include "a10_effects.hpp"

#define TFT_EXPECT(cond) \
    do {                 \
        if (!(cond)) {   \
            return __LINE__; \
        }                \
    } while (false)

int main() {
    using namespace tft::combat::a10;

    TFT_EXPECT(descriptor().state == tft::integration::AdapterState::pending_audit);

    FixedEffectTable<4> table(3);
    table.begin_tick();

    TFT_EXPECT(table.apply(1, 100, EffectOrigin::Invalid, 1, 500, 1000) == ApplyStatus::RejectedOrigin);
    TFT_EXPECT(table.apply(1, 100, EffectOrigin::Unknown, 1, 500, 1000) == ApplyStatus::RejectedOrigin);
    TFT_EXPECT(table.apply(1, 100, EffectOrigin::Item, 2, 1500, 2000) == ApplyStatus::Applied);
    TFT_EXPECT(table.apply(1, 100, EffectOrigin::Item, 2, 1500, 3000) == ApplyStatus::Refreshed);
    TFT_EXPECT(table.apply(1, 100, EffectOrigin::Item, 5, 1500, 3000) == ApplyStatus::Invalid);
    TFT_EXPECT(table.total_modifier_bp(1) == 3000);
    TFT_EXPECT(table.apply(1, 101, EffectOrigin::Trait, 1, 1000, 1000) == ApplyStatus::Applied);
    TFT_EXPECT(table.apply(1, 102, EffectOrigin::Trait, 1, 1000, 1000) == ApplyStatus::TriggerBudgetExceeded);

    TFT_EXPECT(table.expire_before(1000) == 1);
    TFT_EXPECT(table.active_count() == 1);

    // Exhaust capacity cleanly without ever minting instance_id == 0.
    table.begin_tick();
    FixedEffectTable<2> cap_table(10);
    cap_table.begin_tick();
    TFT_EXPECT(cap_table.apply(1, 200, EffectOrigin::Ability, 1, 100, 1000) == ApplyStatus::Applied);
    TFT_EXPECT(cap_table.apply(1, 201, EffectOrigin::Ability, 1, 100, 1000) == ApplyStatus::Applied);
    TFT_EXPECT(cap_table.apply(1, 202, EffectOrigin::Ability, 1, 100, 1000) == ApplyStatus::CapacityExceeded);
    return 0;
}
