#include "a07_geometry.hpp"

#include <cstdlib>

namespace tft::combat::a07 {
namespace {

struct CubeCoord {
    std::int64_t q;
    std::int64_t r;
    std::int64_t s;
};

[[nodiscard]] CubeCoord odd_r_to_cube(tft::contracts::v1::Cell c) noexcept {
    // Parity-safe 64-bit odd-r offset -> cube conversion avoiding 32-bit overflow and negative shifts.
    const std::int64_t col = static_cast<std::int64_t>(c.col);
    const std::int64_t row = static_cast<std::int64_t>(c.row);
    const std::int64_t parity = (row % 2 != 0) ? 1LL : 0LL;
    const std::int64_t q = col - (row - parity) / 2;
    const std::int64_t r = row;
    const std::int64_t s = -q - r;
    return {q, r, s};
}

[[nodiscard]] bool tie_beats(
    std::uint32_t dist_a,
    const TargetCandidate& a,
    std::uint32_t dist_b,
    const TargetCandidate& b) noexcept {
    if (dist_a != dist_b) {
        return dist_a < dist_b;
    }
    if (a.cell.row != b.cell.row) {
        return a.cell.row < b.cell.row;
    }
    if (a.cell.col != b.cell.col) {
        return a.cell.col < b.cell.col;
    }
    return a.unit_id < b.unit_id;
}

}  // namespace

tft::integration::AdapterSpec descriptor() noexcept {
    return {
        "combat.v1",
        "A07",
        "CombatInput",
        "CombatResult / TraceEvent",
        tft::integration::AdapterState::pending_audit,
    };
}

bool cell_in_bounds(tft::contracts::v1::Cell c, BoardDims dims) noexcept {
    if (dims.cols < 1 || dims.cols > 32 || dims.rows < 1 || dims.rows > 32) {
        return false;
    }
    if (c.col < 0 || c.row < 0) {
        return false;
    }
    return static_cast<std::uint32_t>(c.col) < dims.cols
        && static_cast<std::uint32_t>(c.row) < dims.rows;
}

std::uint64_t hex_distance(tft::contracts::v1::Cell a, tft::contracts::v1::Cell b) noexcept {
    const CubeCoord ca = odd_r_to_cube(a);
    const CubeCoord cb = odd_r_to_cube(b);
    const std::int64_t dq = std::abs(ca.q - cb.q);
    const std::int64_t dr = std::abs(ca.r - cb.r);
    const std::int64_t ds = std::abs(ca.s - cb.s);
    return static_cast<std::uint64_t>((dq + dr + ds) / 2);
}

TargetSelection select_nearest_target(
    tft::contracts::v1::UnitId actor_id,
    tft::contracts::v1::TeamId actor_team,
    tft::contracts::v1::Cell actor_cell,
    std::uint32_t range_hex,
    BoardDims dims,
    std::span<const TargetCandidate> candidates) noexcept {
    if (actor_id == 0 || actor_team >= 2 || range_hex < 1 || range_hex > 64
        || !cell_in_bounds(actor_cell, dims)) {
        return {TargetStatus::Invalid, std::nullopt, 0};
    }

    const TargetCandidate* best = nullptr;
    std::uint32_t best_dist = 0;
    bool saw_enemy = false;

    for (const auto& cand : candidates) {
        if (!cand.alive || cand.unit_id == 0 || cand.unit_id == actor_id) {
            continue;
        }
        if (cand.team >= 2 || cand.team == actor_team || !cell_in_bounds(cand.cell, dims)) {
            continue;
        }
        saw_enemy = true;
        const std::uint64_t d64 = hex_distance(actor_cell, cand.cell);
        if (d64 > static_cast<std::uint64_t>(range_hex)) {
            continue;
        }
        const auto d = static_cast<std::uint32_t>(d64);
        if (best == nullptr || tie_beats(d, cand, best_dist, *best)) {
            best = &cand;
            best_dist = d;
        }
    }

    if (best != nullptr) {
        return {TargetStatus::Selected, best->unit_id, best_dist};
    }
    return {
        saw_enemy ? TargetStatus::OutOfRange : TargetStatus::NoneAvailable,
        std::nullopt,
        0,
    };
}

}  // namespace tft::combat::a07
