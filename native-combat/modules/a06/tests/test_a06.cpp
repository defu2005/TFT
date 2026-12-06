#include "a06_damage.hpp"

#define TFT_EXPECT(cond) \
    do {                 \
        if (!(cond)) {   \
            return __LINE__; \
        }                \
    } while (false)

int main() {
    using namespace tft::contracts::v1;
    using namespace tft::combat::a06;

    TFT_EXPECT(!validate_real_evidence_provenance(ProvenanceTag::Invalid));
    TFT_EXPECT(!validate_real_evidence_provenance(ProvenanceTag::Synthetic));
    TFT_EXPECT(!validate_real_evidence_provenance(ProvenanceTag::Unknown));
    TFT_EXPECT(validate_real_evidence_provenance(ProvenanceTag::Real));
    TFT_EXPECT(descriptor().state == tft::integration::AdapterState::pending_audit);

    DamageInput in{};
    in.actor = 1;
    in.target = 2;
    in.kind = DamageKind::physical;
    in.base_mhp = 100000;
    in.resistance = 100;
    in.critical = true;
    in.crit_multiplier_bp = 15000;
    in.amplification_bp = 10000;
    in.reduction_bp = 10000;
    in.hp_before_mhp = 50000;
    in.shield_before_mhp = 10000;

    const DamageResult out = compute_damage(in);
    TFT_EXPECT(out.raw_mhp == 150000);
    TFT_EXPECT(out.mitigated_mhp == 75000);
    TFT_EXPECT(out.absorbed_mhp == 10000);
    TFT_EXPECT(out.shield_after_mhp == 0);
    TFT_EXPECT(out.hp_after_mhp == 0);
    TFT_EXPECT(out.hp_delta_mhp == -50000);
    TFT_EXPECT(out.overkill_mhp == 15000);
    TFT_EXPECT(!out.displayed_mhp.has_value());

    DamageInput true_in = in;
    true_in.kind = DamageKind::true_damage;
    true_in.critical = false;
    true_in.shield_before_mhp = 0;
    true_in.hp_before_mhp = 200000;
    const DamageResult true_out = compute_damage(true_in);
    TFT_EXPECT(true_out.mitigated_mhp == 100000);
    TFT_EXPECT(true_out.overkill_mhp == 0);
    return 0;
}
