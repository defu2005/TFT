#include "integration/registry.hpp"
#include <array>

namespace tft::integration {
namespace {
constexpr std::array<AdapterSpec,9> entries{{
    {"legacy.v01","A00","21-column scenario TSV","legacy trace TSV / summary JSON",AdapterState::legacy_only},
    {"patch.v1","A05","patch source register","patch.schema.json",AdapterState::pending_audit},
    {"damage.v1","A06","DamageInput","DamageResult",AdapterState::pending_audit},
    {"combat.v1","A00,A07-A15","CombatInput","CombatResult / TraceEvent",AdapterState::pending_audit},
    {"evidence.v1","A01-A04,A24","video manifest / evidence / trace","comparison report",AdapterState::pending_audit},
    {"lobby.v1","A16-A18","LobbySnapshot / ActionRequest","StepResult",AdapterState::pending_audit},
    {"observation.v1","A19","private lobby state / observation history","PlayerObservation",AdapterState::pending_audit},
    {"env.v1","A20","observation / action","StepResult / batch",AdapterState::pending_audit},
    {"selfplay.v1","A21,A22","versioned environment / policy","trajectories / receipts",AdapterState::pending_audit}
}};
}
std::span<const AdapterSpec> adapters() noexcept {return entries;}
const AdapterSpec* find_adapter(std::string_view id) noexcept {for(const auto& e:entries)if(e.id==id)return &e;return nullptr;}
const AdapterSpec& require_v1_adapter(std::string_view id,contracts::v1::Version version){
    using namespace contracts::v1;
    require_version(version);const auto* a=find_adapter(id);
    if(!a)throw ContractError(ErrorCode::unknown_adapter,"unknown adapter");
    if(a->state!=AdapterState::ready)throw ContractError(ErrorCode::adapter_not_ready,"adapter not approved for v1");
    return *a;
}
}
