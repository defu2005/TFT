#pragma once

#include "contracts/v1/types.hpp"
#include "integration/registry.hpp"
#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>

namespace tft::combat::a10 {

enum class EffectOrigin : std::uint16_t {
    Invalid = 0,
    Trait = 1,
    Item = 2,
    Augment = 3,
    Ability = 4,
    Unknown = 0xFFFF
};

static_assert(static_cast<std::uint16_t>(EffectOrigin::Invalid) == 0);
static_assert(static_cast<std::uint16_t>(EffectOrigin::Unknown) != 0);

enum class ApplyStatus : std::uint16_t {
    Invalid = 0,
    Applied = 1,
    Refreshed = 2,
    CapacityExceeded = 3,
    TriggerBudgetExceeded = 4,
    RejectedOrigin = 5,
    Unknown = 0xFFFF
};

static_assert(static_cast<std::uint16_t>(ApplyStatus::Invalid) == 0);
static_assert(static_cast<std::uint16_t>(ApplyStatus::Unknown) != 0);

struct EffectSlot {
    std::uint64_t instance_id{0};
    std::uint32_t effect_key{0};
    tft::contracts::v1::UnitId owner_unit{0};
    EffectOrigin origin{EffectOrigin::Invalid};
    std::uint16_t stacks{0};
    std::uint16_t max_stacks{1};
    std::int32_t modifier_bp{0};
    tft::contracts::v1::TimeMs expires_at_ms{0};
    bool active{false};
};

[[nodiscard]] tft::integration::AdapterSpec descriptor() noexcept;

template <std::size_t Capacity = 64>
class FixedEffectTable {
public:
    static_assert(Capacity > 0 && Capacity <= 1024);

    explicit constexpr FixedEffectTable(std::uint32_t max_triggers_per_tick = 128) noexcept
        : max_triggers_per_tick_(max_triggers_per_tick) {}

    void begin_tick() noexcept { triggers_this_tick_ = 0; }
    [[nodiscard]] std::size_t active_count() const noexcept { return count_; }
    [[nodiscard]] std::uint32_t triggers_this_tick() const noexcept { return triggers_this_tick_; }

    ApplyStatus apply(
        tft::contracts::v1::UnitId owner_unit,
        std::uint32_t effect_key,
        EffectOrigin origin,
        std::uint16_t max_stacks,
        std::int32_t modifier_bp,
        tft::contracts::v1::TimeMs expires_at_ms) noexcept {
        if (origin != EffectOrigin::Trait && origin != EffectOrigin::Item
            && origin != EffectOrigin::Augment && origin != EffectOrigin::Ability) {
            return ApplyStatus::RejectedOrigin;
        }
        if (owner_unit == 0 || effect_key == 0 || max_stacks == 0
            || expires_at_ms < 0 || expires_at_ms > tft::contracts::v1::max_combat_ms
            || modifier_bp < -100000 || modifier_bp > 100000) {
            return ApplyStatus::Invalid;
        }
        if (triggers_this_tick_ >= max_triggers_per_tick_) {
            return ApplyStatus::TriggerBudgetExceeded;
        }
        ++triggers_this_tick_;

        for (std::size_t i = 0; i < count_; ++i) {
            auto& slot = slots_[i];
            if (slot.active && slot.owner_unit == owner_unit
                && slot.effect_key == effect_key && slot.origin == origin) {
                // Reject conflicting max_stacks before mutating slot state so refresh is order-independent.
                if (slot.max_stacks != max_stacks) {
                    --triggers_this_tick_;
                    return ApplyStatus::Invalid;
                }
                if (slot.stacks < slot.max_stacks) {
                    ++slot.stacks;
                }
                if (expires_at_ms > slot.expires_at_ms) {
                    slot.expires_at_ms = expires_at_ms;
                }
                slot.modifier_bp = modifier_bp;
                return ApplyStatus::Refreshed;
            }
        }

        if (count_ >= Capacity || next_instance_id_ == std::numeric_limits<std::uint64_t>::max()) {
            return count_ >= Capacity
                ? ApplyStatus::CapacityExceeded
                : ApplyStatus::TriggerBudgetExceeded;
        }
        slots_[count_] = EffectSlot{
            next_instance_id_++,
            effect_key,
            owner_unit,
            origin,
            1,
            max_stacks,
            modifier_bp,
            expires_at_ms,
            true,
        };
        ++count_;
        return ApplyStatus::Applied;
    }

    std::size_t expire_before(tft::contracts::v1::TimeMs now_ms) noexcept {
        std::size_t removed = 0;
        std::size_t dst = 0;
        for (std::size_t i = 0; i < count_; ++i) {
            if (slots_[i].active && slots_[i].expires_at_ms > now_ms) {
                slots_[dst++] = slots_[i];
            } else {
                ++removed;
            }
        }
        count_ = dst;
        return removed;
    }

    [[nodiscard]] std::int64_t total_modifier_bp(tft::contracts::v1::UnitId owner_unit) const noexcept {
        std::int64_t sum = 0;
        for (std::size_t i = 0; i < count_; ++i) {
            if (slots_[i].active && slots_[i].owner_unit == owner_unit) {
                sum += static_cast<std::int64_t>(slots_[i].modifier_bp)
                     * static_cast<std::int64_t>(slots_[i].stacks);
            }
        }
        return sum;
    }

private:
    std::array<EffectSlot, Capacity> slots_{};
    std::size_t count_{0};
    std::uint64_t next_instance_id_{1};
    std::uint32_t triggers_this_tick_{0};
    std::uint32_t max_triggers_per_tick_{128};
};

}  // namespace tft::combat::a10
