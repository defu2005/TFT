#pragma once

#include "contracts/v1/types.hpp"
#include "integration/registry.hpp"
#include <cstdint>

namespace tft::combat::a06 {

enum class ProvenanceTag : std::uint16_t {
    Invalid = 0,
    Real = 1,
    Synthetic = 2,
    Unknown = 0xFFFF
};

static_assert(static_cast<std::uint16_t>(ProvenanceTag::Invalid) == 0);
static_assert(static_cast<std::uint16_t>(ProvenanceTag::Unknown) != 0);
static_assert(ProvenanceTag::Real != ProvenanceTag::Synthetic);

[[nodiscard]] tft::integration::AdapterSpec descriptor() noexcept;
[[nodiscard]] bool validate_real_evidence_provenance(ProvenanceTag tag) noexcept;
[[nodiscard]] tft::contracts::v1::DamageResult compute_damage(
    const tft::contracts::v1::DamageInput& input);

}  // namespace tft::combat::a06
