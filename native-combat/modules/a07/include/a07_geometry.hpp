#pragma once

#include "contracts/v1/types.hpp"
#include "integration/registry.hpp"
#include <cstdint>
#include <optional>
#include <span>

namespace tft::combat::a07 {

enum class TargetStatus : std::uint16_t {
    Invalid = 0,
    Selected = 1,
    OutOfRange = 2,
    NoneAvailable = 3,
    Unknown = 0xFFFF
};

static_assert(static_cast<std::uint16_t>(TargetStatus::Invalid) == 0);
static_assert(static_cast<std::uint16_t>(TargetStatus::Unknown) != 0);

struct BoardDims {
    std::uint32_t cols{7};
    std::uint32_t rows{8};
};

struct TargetCandidate {
    tft::contracts::v1::UnitId unit_id{0};
    tft::contracts::v1::TeamId team{0};
    tft::contracts::v1::Cell cell{0, 0};
    bool alive{false};
};

struct TargetSelection {
    TargetStatus status{TargetStatus::Invalid};
    std::optional<tft::contracts::v1::UnitId> target_id;
    std::uint32_t distance_hex{0};
};

[[nodiscard]] tft::integration::AdapterSpec descriptor() noexcept;
[[nodiscard]] bool cell_in_bounds(tft::contracts::v1::Cell c, BoardDims dims) noexcept;
[[nodiscard]] std::uint64_t hex_distance(
    tft::contracts::v1::Cell a, tft::contracts::v1::Cell b) noexcept;
[[nodiscard]] TargetSelection select_nearest_target(
    tft::contracts::v1::UnitId actor_id,
    tft::contracts::v1::TeamId actor_team,
    tft::contracts::v1::Cell actor_cell,
    std::uint32_t range_hex,
    BoardDims dims,
    std::span<const TargetCandidate> candidates) noexcept;

}  // namespace tft::combat::a07
