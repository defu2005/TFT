#pragma once

#include "contracts/v1/types.hpp"
#include "integration/registry.hpp"
#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace tft::combat::a08 {

enum class ScheduleStatus : std::uint16_t {
    Invalid = 0,
    Scheduled = 1,
    EventBudgetExceeded = 2,
    OutOfBoundsTime = 3,
    Unknown = 0xFFFF
};

static_assert(static_cast<std::uint16_t>(ScheduleStatus::Invalid) == 0);
static_assert(static_cast<std::uint16_t>(ScheduleStatus::Unknown) != 0);

struct PrngState {
    std::uint64_t state{0};
};

struct ScheduledEvent {
    tft::contracts::v1::EventKey key;
    tft::contracts::v1::EventKind kind;
    tft::contracts::v1::UnitId actor{0};
    std::uint32_t payload{0};
};

inline constexpr std::uint32_t kSubstreamVersion = 1U;
inline constexpr std::uint64_t kSubstreamCombatTargetingV1 = 0x54415247455431ULL;
inline constexpr std::uint64_t kSubstreamCombatCritV1 = 0x4352495431ULL;
inline constexpr std::uint64_t kSubstreamCombatEffectsV1 = 0x45464645435431ULL;

[[nodiscard]] tft::integration::AdapterSpec descriptor() noexcept;
[[nodiscard]] PrngState derive_substream(
    tft::contracts::v1::Seed root_seed, std::uint64_t domain_tag) noexcept;
[[nodiscard]] std::uint64_t next_u64(PrngState& rng) noexcept;
[[nodiscard]] std::uint32_t next_bounded(PrngState& rng, std::uint32_t bound) noexcept;

template <std::size_t Capacity = 256>
class FixedEventQueue {
public:
    static_assert(Capacity > 0 && Capacity <= tft::contracts::v1::max_events);

    [[nodiscard]] std::size_t size() const noexcept { return count_; }
    [[nodiscard]] bool empty() const noexcept { return count_ == 0; }
    [[nodiscard]] std::uint32_t emitted_count() const noexcept { return total_scheduled_; }

    ScheduleStatus push(
        tft::contracts::v1::TimeMs time_ms,
        std::uint16_t phase,
        tft::contracts::v1::EventKind kind,
        tft::contracts::v1::UnitId actor,
        std::uint32_t payload = 0) noexcept {
        if (time_ms < 0 || time_ms > tft::contracts::v1::max_combat_ms) {
            return ScheduleStatus::OutOfBoundsTime;
        }
        if (count_ >= Capacity || total_scheduled_ >= tft::contracts::v1::max_events) {
            return ScheduleStatus::EventBudgetExceeded;
        }
        const ScheduledEvent ev{
            {time_ms, phase, next_seq_++},
            kind,
            actor,
            payload,
        };
        ++total_scheduled_;
        // Maintain ascending EventKey order deterministically without heap allocation.
        std::size_t pos = count_;
        while (pos > 0 && ev.key < items_[pos - 1].key) {
            items_[pos] = items_[pos - 1];
            --pos;
        }
        items_[pos] = ev;
        ++count_;
        return ScheduleStatus::Scheduled;
    }

    std::optional<ScheduledEvent> pop_next() noexcept {
        if (count_ == 0) {
            return std::nullopt;
        }
        const ScheduledEvent front = items_[0];
        for (std::size_t i = 1; i < count_; ++i) {
            items_[i - 1] = items_[i];
        }
        --count_;
        return front;
    }

private:
    std::array<ScheduledEvent, Capacity> items_{};
    std::size_t count_{0};
    std::uint32_t next_seq_{0};
    std::uint32_t total_scheduled_{0};
};

}  // namespace tft::combat::a08
