#include "a08_scheduler.hpp"

#define TFT_EXPECT(cond) \
    do {                 \
        if (!(cond)) {   \
            return __LINE__; \
        }                \
    } while (false)

int main() {
    using namespace tft::contracts::v1;
    using namespace tft::combat::a08;

    PrngState s1 = derive_substream(42ULL, kSubstreamCombatTargetingV1);
    PrngState s2 = derive_substream(42ULL, kSubstreamCombatTargetingV1);
    for (int i = 0; i < 8; ++i) {
        TFT_EXPECT(next_u64(s1) == next_u64(s2));
        TFT_EXPECT(next_bounded(s1, 5U) < 5U);
        TFT_EXPECT(next_bounded(s2, 5U) < 5U);
    }

    FixedEventQueue<6> q;
    TFT_EXPECT(q.push(500, 1, EventKind::attack_hit, 10, 100) == ScheduleStatus::Scheduled);
    TFT_EXPECT(q.push(500, 1, EventKind::attack_hit, 10, 200) == ScheduleStatus::Scheduled);
    TFT_EXPECT(q.push(250, 2, EventKind::attack_start, 10, 1) == ScheduleStatus::Scheduled);
    TFT_EXPECT(q.push(500, 0, EventKind::cast, 11, 2) == ScheduleStatus::Scheduled);
    TFT_EXPECT(q.push(-1, 0, EventKind::wait, 10) == ScheduleStatus::OutOfBoundsTime);
    TFT_EXPECT(q.push(600, 0, EventKind::wait, 10) == ScheduleStatus::Scheduled);
    TFT_EXPECT(q.push(700, 0, EventKind::wait, 10) == ScheduleStatus::Scheduled);
    TFT_EXPECT(q.push(800, 0, EventKind::wait, 10) == ScheduleStatus::EventBudgetExceeded);

    const auto e1 = q.pop_next();
    const auto e2 = q.pop_next();
    const auto e3 = q.pop_next();
    const auto e4 = q.pop_next();
    TFT_EXPECT(e1.has_value() && e1->key.time_ms == 250);
    TFT_EXPECT(e2.has_value() && e2->key.time_ms == 500 && e2->key.phase == 0);
    TFT_EXPECT(e3.has_value() && e3->key.time_ms == 500 && e3->key.phase == 1 && e3->payload == 100);
    TFT_EXPECT(e4.has_value() && e4->key.time_ms == 500 && e4->key.phase == 1 && e4->payload == 200 && e3->key.sequence < e4->key.sequence);
    return 0;
}
