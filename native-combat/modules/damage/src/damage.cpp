#include "tft_damage/damage.hpp"
#include <algorithm>
#include <limits>
#include <stdexcept>

namespace tft::damage {
namespace {
void bounded(Amount value, Amount lo, Amount hi, const char* field) {
    if (value < lo || value > hi) throw std::invalid_argument(field);
}
void validate_target(const Target& t) {
    bounded(t.max_hp_mhp, 1, max_input_mhp, "max HP out of range");
    bounded(t.hp_mhp, 1, t.max_hp_mhp, "target must be alive with valid HP");
    bounded(t.armor, -10000, 10000, "armor out of range");
    bounded(t.mr, -10000, 10000, "MR out of range");
}
void validate_modifiers(Rate amp, Rate reduction) {
    bounded(amp, 0, 100000, "amplification factor out of range");
    bounded(reduction, 0, one_bp, "reduction out of range");
}
// Nonnegative rational arithmetic, ties up. Check multiplication before it occurs;
// round from quotient/remainder, never add half a denominator to the product.
Amount ratio(Amount x, Amount num, Amount den) {
    if (x < 0 || num < 0 || den <= 0) throw std::invalid_argument("invalid ratio");
    if (num == 0) return 0;
    if (x > std::numeric_limits<Amount>::max() / num) throw std::overflow_error("ratio product overflow");
    const Amount product = x * num;
    const Amount q = product / den;
    const bool round_up = product % den >= den / 2 + den % 2;
    // q can equal INT64_MAX only with no remainder, so the increment is safe.
    return q + static_cast<Amount>(round_up);
}
Amount resist(Amount damage, Amount r) {
    return r >= 0 ? ratio(damage, 100, 100+r) : ratio(damage, 100-2*r, 100-r);
}
} // namespace

DamageResult resolve(const Hit& h, const Target& t, std::span<const Amount> shields) {
    validate_target(t);
    bounded(h.raw_mhp, 0, max_input_mhp, "raw damage out of range");
    bounded(h.crit_factor_bp, one_bp, 100000, "crit factor out of range");
    validate_modifiers(h.amp_factor_bp, h.reduction_bp);
    for (Amount s : shields) bounded(s, 0, max_input_mhp, "shield out of range");
    DamageResult r;
    r.raw_mhp = h.raw_mhp;
    r.after_crit_mhp = h.critical ? ratio(h.raw_mhp, h.crit_factor_bp, one_bp) : h.raw_mhp;
    r.after_amp_mhp = ratio(r.after_crit_mhp, h.amp_factor_bp, one_bp);
    switch (h.kind) {
        case Kind::physical: r.after_resistance_mhp = resist(r.after_amp_mhp, t.armor); break;
        case Kind::magic: r.after_resistance_mhp = resist(r.after_amp_mhp, t.mr); break;
        case Kind::true_damage: r.after_resistance_mhp = r.after_amp_mhp; break;
        default: throw std::invalid_argument("unknown damage kind");
    }
    r.mitigated_mhp = ratio(r.after_resistance_mhp, one_bp-h.reduction_bp, one_bp);
    r.displayed_candidate_hp = ratio(r.mitigated_mhp, 1, 1000);
    Amount remaining = r.mitigated_mhp;
    r.shields.reserve(shields.size());
    for (Amount s : shields) {
        const Amount used = std::min(s, remaining);
        remaining -= used;
        r.shields.push_back({s, used, s-used});
    }
    r.absorbed_mhp = r.mitigated_mhp - remaining;
    r.hp_before_mhp = t.hp_mhp;
    r.hp_loss_mhp = std::min(t.hp_mhp, remaining);
    r.hp_after_mhp = t.hp_mhp - r.hp_loss_mhp;
    r.hp_delta_mhp = -r.hp_loss_mhp;
    r.overkill_mhp = remaining - r.hp_loss_mhp;
    return r;
}

HealResult heal(const Heal& h, const Target& t) {
    validate_target(t);
    bounded(h.raw_mhp, 0, max_input_mhp, "raw healing out of range");
    validate_modifiers(h.amp_factor_bp, h.reduction_bp);
    HealResult r;
    r.raw_mhp = h.raw_mhp;
    r.after_amp_mhp = ratio(h.raw_mhp, h.amp_factor_bp, one_bp);
    r.effective_mhp = ratio(r.after_amp_mhp, one_bp-h.reduction_bp, one_bp);
    r.hp_before_mhp = t.hp_mhp;
    r.hp_delta_mhp = std::min(r.effective_mhp, t.max_hp_mhp-t.hp_mhp);
    r.hp_after_mhp = t.hp_mhp + r.hp_delta_mhp;
    r.overheal_mhp = r.effective_mhp - r.hp_delta_mhp;
    return r;
}
} // namespace tft::damage
