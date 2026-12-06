#include "a06_damage.hpp"

#include <algorithm>

namespace tft::combat::a06 {
namespace {

using namespace tft::contracts::v1;

[[nodiscard]] AmountMilli clamp_amount(std::int64_t value) noexcept {
    if (value <= 0) {
        return 0;
    }
    if (value >= max_amount) {
        return max_amount;
    }
    return value;
}

[[nodiscard]] AmountMilli mul_bp_floor(AmountMilli base, std::uint32_t bp) noexcept {
    const std::int64_t clamped_base = clamp_amount(base);
    if (clamped_base == 0 || bp == 0) {
        return 0;
    }
    if (bp <= 100000 && clamped_base <= max_amount / 100000LL) {
        return clamp_amount((clamped_base * static_cast<std::int64_t>(bp)) / 10000LL);
    }
    // Overflow-safe decomposition: (q * 10000 + r) * bp / 10000 without __int128.
    const std::int64_t q = clamped_base / 10000LL;
    const std::int64_t r = clamped_base % 10000LL;
    const std::int64_t bp64 = static_cast<std::int64_t>(bp);
    if (q > max_amount / bp64) {
        return max_amount;
    }
    return clamp_amount(q * bp64 + (r * bp64) / 10000LL);
}

[[nodiscard]] AmountMilli mitigate_by_resistance(AmountMilli raw_mhp, std::int32_t resistance) noexcept {
    if (raw_mhp <= 0) {
        return 0;
    }
    if (resistance >= 0) {
        const std::int64_t denom = 100LL + static_cast<std::int64_t>(resistance);
        const std::int64_t q = raw_mhp / denom;
        const std::int64_t r = raw_mhp % denom;
        return clamp_amount(q * 100LL + (r * 100LL) / denom);
    }
    const std::int64_t neg = -static_cast<std::int64_t>(resistance);
    const std::int64_t bonus_denom = 100LL + neg;
    // Standard amplification factor: 2 - 100/(100+neg) = (100 + 2*neg)/(100 + neg).
    const std::int64_t q = raw_mhp / bonus_denom;
    const std::int64_t r = raw_mhp % bonus_denom;
    const std::int64_t num = 100LL + 2LL * neg;
    if (q > max_amount / num) {
        return max_amount;
    }
    return clamp_amount(q * num + (r * num) / bonus_denom);
}

}  // namespace

tft::integration::AdapterSpec descriptor() noexcept {
    return {
        "damage.v1",
        "A06",
        "DamageInput",
        "DamageResult",
        tft::integration::AdapterState::pending_audit,
    };
}

bool validate_real_evidence_provenance(ProvenanceTag tag) noexcept {
    return tag == ProvenanceTag::Real;
}

DamageResult compute_damage(const DamageInput& input) {
    validate(input);

    AmountMilli offensive = clamp_amount(input.base_mhp);
    if (input.critical) {
        offensive = mul_bp_floor(offensive, input.crit_multiplier_bp);
    }
    offensive = mul_bp_floor(offensive, input.amplification_bp);

    AmountMilli after_res = offensive;
    if (input.kind != DamageKind::true_damage) {
        after_res = mitigate_by_resistance(offensive, input.resistance);
    }
    const AmountMilli mitigated = mul_bp_floor(after_res, input.reduction_bp);

    const AmountMilli absorbed = std::min(mitigated, input.shield_before_mhp);
    const AmountMilli post_shield = mitigated - absorbed;
    const AmountMilli hp_loss = std::min(post_shield, input.hp_before_mhp);
    const AmountMilli overkill = post_shield - hp_loss;

    DamageResult out{};
    out.raw_mhp = offensive;
    out.mitigated_mhp = mitigated;
    out.displayed_mhp = std::nullopt;
    out.absorbed_mhp = absorbed;
    out.hp_before_mhp = input.hp_before_mhp;
    out.hp_after_mhp = input.hp_before_mhp - hp_loss;
    out.hp_delta_mhp = -hp_loss;
    out.overkill_mhp = overkill;
    out.shield_before_mhp = input.shield_before_mhp;
    out.shield_after_mhp = input.shield_before_mhp - absorbed;

    validate(out);
    return out;
}

}  // namespace tft::combat::a06
