#include "a07_geometry.hpp"

#include <array>
#include <limits>

#define TFT_EXPECT(cond) \
    do {                 \
        if (!(cond)) {   \
            return __LINE__; \
        }                \
    } while (false)

int main() {
    using namespace tft::contracts::v1;
    using namespace tft::combat::a07;

    constexpr BoardDims dims{7, 8};
    TFT_EXPECT(cell_in_bounds(Cell{0, 0}, dims));
    TFT_EXPECT(!cell_in_bounds(Cell{7, 0}, dims));
    TFT_EXPECT(hex_distance(Cell{2, 2}, Cell{2, 2}) == 0);
    TFT_EXPECT(hex_distance(Cell{2, 2}, Cell{3, 2}) == 1);
    TFT_EXPECT(hex_distance(
        Cell{std::numeric_limits<std::int32_t>::min(), std::numeric_limits<std::int32_t>::min()},
        Cell{std::numeric_limits<std::int32_t>::max(), std::numeric_limits<std::int32_t>::max()}) > 0);

    const std::array<TargetCandidate, 3> candidates{{
        {10, 1, Cell{4, 2}, true},
        {8, 1, Cell{2, 3}, true},
        {9, 0, Cell{2, 1}, true},
    }};
    // Actor unit_id 0 is valid per contracts/v1 UnitId semantics.
    const TargetSelection picked = select_nearest_target(0, 0, Cell{2, 2}, 2, dims, candidates);
    TFT_EXPECT(picked.status == TargetStatus::Selected);
    TFT_EXPECT(picked.target_id.has_value() && *picked.target_id == 8);
    TFT_EXPECT(picked.distance_hex == 1);

    // Exercise row -> col -> unit_id tie-breaking in reverse candidate order.
    const std::array<TargetCandidate, 2> row_tie{{
        {5, 1, Cell{2, 3}, true},
        {99, 1, Cell{2, 1}, true},
    }};
    TFT_EXPECT(select_nearest_target(1, 0, Cell{2, 2}, 2, dims, row_tie).target_id == 99);

    const std::array<TargetCandidate, 2> col_tie{{
        {3, 1, Cell{3, 2}, true},
        {77, 1, Cell{1, 2}, true},
    }};
    TFT_EXPECT(select_nearest_target(1, 0, Cell{2, 2}, 2, dims, col_tie).target_id == 77);

    const std::array<TargetCandidate, 2> id_tie{{
        {42, 1, Cell{3, 2}, true},
        {12, 1, Cell{3, 2}, true},
    }};
    TFT_EXPECT(select_nearest_target(1, 0, Cell{2, 2}, 2, dims, id_tie).target_id == 12);

    const TargetSelection oob = select_nearest_target(1, 2, Cell{2, 2}, 1, dims, candidates);
    TFT_EXPECT(oob.status == TargetStatus::Invalid);
    return 0;
}
