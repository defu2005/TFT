#include "a08_scheduler.hpp"

namespace tft::combat::a08 {
namespace {

[[nodiscard]] std::uint64_t splitmix64_step(std::uint64_t& x) noexcept {
    x += 0x9E3779B97F4A7C15ULL;
    std::uint64_t z = x;
    z = (z ^ (z >> 30U)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27U)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31U);
}

}  // namespace

tft::integration::AdapterSpec descriptor() noexcept {
    return {
        "combat.v1",
        "A08",
        "CombatInput",
        "CombatResult / TraceEvent",
        tft::integration::AdapterState::pending_audit,
    };
}

PrngState derive_substream(tft::contracts::v1::Seed root_seed, std::uint64_t domain_tag) noexcept {
    std::uint64_t mixed = root_seed ^ (domain_tag * 0x9E3779B97F4A7C15ULL);
    const std::uint64_t initial = splitmix64_step(mixed);
    return PrngState{initial};
}

std::uint64_t next_u64(PrngState& rng) noexcept {
    return splitmix64_step(rng.state);
}

std::uint32_t next_bounded(PrngState& rng, std::uint32_t bound) noexcept {
    if (bound <= 1U) {
        return 0U;
    }
    // Portable 32-bit Lemire unbiased bounded rejection sampling (MSVC + GCC/Clang exact parity).
    const std::uint32_t threshold = (0U - bound) % bound;
    for (;;) {
        const std::uint32_t sample = static_cast<std::uint32_t>(next_u64(rng) >> 32U);
        const std::uint64_t m = static_cast<std::uint64_t>(sample) * static_cast<std::uint64_t>(bound);
        const std::uint32_t low = static_cast<std::uint32_t>(m);
        if (low >= threshold) {
            return static_cast<std::uint32_t>(m >> 32U);
        }
    }
}

}  // namespace tft::combat::a08
