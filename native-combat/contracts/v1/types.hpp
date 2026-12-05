#pragma once
#include <compare>
#include <cstdint>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace tft::contracts::v1 {
using UnitId=std::uint32_t;
using PlayerId=std::uint8_t;
using TeamId=std::uint8_t;
using TimeMs=std::int64_t;
using AmountMilli=std::int64_t;
using Seed=std::uint64_t;
inline constexpr AmountMilli max_amount=1000000000000LL;
inline constexpr TimeMs max_combat_ms=600000;
inline constexpr TimeMs max_lobby_ms=86400000;
inline constexpr std::uint32_t max_events=2000000;
struct Version { std::uint16_t major,minor; auto operator<=>(const Version&) const = default; };
inline constexpr Version version{1,0};
enum class ErrorCode { unsupported_version, invalid_input, unsupported_mechanic, adapter_not_ready, unknown_adapter, event_budget };
class ContractError : public std::runtime_error {
    ErrorCode code_;
public:
    ContractError(ErrorCode code, const std::string& message):std::runtime_error(message),code_(code){}
    ErrorCode code() const noexcept { return code_; }
};
void require_version(Version);
struct Cell { std::int32_t col,row; auto operator<=>(const Cell&) const = default; };
struct PatchRef { std::string set,patch,patch_sha256; };
struct RunIdentity {
    Version contract_version; PatchRef patch; std::string contract_sha256,model_version,config_sha256,input_sha256; Seed seed;
};
enum class DamageKind { physical, magic, true_damage };
struct DamageInput {
    UnitId actor,target; DamageKind kind; AmountMilli base_mhp; std::int32_t resistance; bool critical;
    std::uint32_t crit_multiplier_bp,amplification_bp,reduction_bp;
    AmountMilli hp_before_mhp,shield_before_mhp;
};
struct DamageResult {
    AmountMilli raw_mhp,mitigated_mhp; std::optional<AmountMilli> displayed_mhp;
    AmountMilli absorbed_mhp,hp_before_mhp,hp_after_mhp,hp_delta_mhp,overkill_mhp,shield_before_mhp,shield_after_mhp;
};
struct HealthChange { AmountMilli before_mhp,after_mhp,delta_mhp; };
struct EventKey { TimeMs time_ms; std::uint16_t phase; std::uint32_t sequence; auto operator<=>(const EventKey&) const = default; };
enum class EventKind { move, wait, target_change, attack_start, attack_hit, cast, spell_hit, damage, heal, shield, mana_change, buff_apply, buff_remove, projectile_launch, projectile_hit, cancel, summon, death };
struct TraceEvent {
    std::uint32_t event_id; EventKey key; EventKind kind; std::optional<UnitId> actor,target;
    std::optional<std::uint32_t> cause_event_id;
    std::optional<DamageKind> damage_kind; std::optional<DamageResult> damage;
    std::optional<HealthChange> health; std::optional<bool> critical;
    std::optional<AmountMilli> actor_mana_m,target_mana_m;
    std::optional<Cell> actor_cell,target_cell; std::optional<std::string> effect_id;
};
struct CombatUnit {
    UnitId unit_id; TeamId team; std::string champion_id; std::uint8_t stars; Cell cell;
    AmountMilli hp_m,max_hp_m,shield_m,ad_m; std::int32_t armor,mr;
    std::uint32_t range; TimeMs attack_period_ms,windup_ms,move_ms;
    std::uint32_t crit_bp,crit_mult_bp; AmountMilli mana_m,mana_cap_m,mana_attack_m,mana_hit_m;
    std::optional<std::string> ability_id; std::vector<std::string> item_ids,trait_ids,effect_ids;
};
struct CombatInput { RunIdentity identity; std::uint32_t board_cols,board_rows; TimeMs max_ms; std::vector<CombatUnit> units; };
enum class Outcome { victory, draw, timeout, invalid_input, unsupported, event_budget };
struct Survivor { UnitId unit_id; TeamId team; AmountMilli hp_m,shield_m,mana_m; Cell cell; };
struct CombatResult {
    Outcome outcome; std::optional<TeamId> winner; TimeMs end_ms; std::uint32_t processed_events;
    std::vector<Survivor> survivors; std::optional<std::string> error_detail;
};
struct TraceManifest { RunIdentity identity; std::string trace_sha256; std::uint32_t event_count; CombatResult result; };
class TraceSink { public: virtual ~TraceSink()=default; virtual void emit(const TraceEvent&)=0; };
class CombatAdapter { public: virtual ~CombatAdapter()=default; virtual CombatResult run(const CombatInput&,TraceSink*)=0; };

// Only player-accessible data in observation. No GlobalLobbyState or RunIdentity/seed.
enum class Phase { planning, combat, carousel, augment, pve, finished };
struct RoundState { std::uint32_t stage,round; Phase phase; TimeMs now_ms,deadline_ms; };
struct VisibleUnit { UnitId unit_id; std::string champion_id; std::uint8_t stars; std::uint32_t slot; std::optional<std::vector<std::string>> item_ids; };
struct ShopOffer { std::uint32_t slot; std::string champion_id; std::uint32_t cost; };
struct InventoryItem { std::uint32_t slot; std::string item_id; };
struct OwnPlayer {
    std::int32_t hp; std::uint32_t level,xp,gold; bool shop_locked;
    std::vector<VisibleUnit> board,bench; std::vector<ShopOffer> shop; std::vector<InventoryItem> inventory;
    std::vector<std::string> augment_ids,augment_choices;
};
struct GoldBand { std::uint32_t lower; std::optional<std::uint32_t> upper; };
template<class T> struct Observed { TimeMs observed_at_ms; T value; };
struct PublicOpponent {
    PlayerId player_id;
    std::optional<Observed<std::int32_t>> hp;
    std::optional<Observed<std::uint32_t>> level;
    std::optional<Observed<GoldBand>> gold_band;
    std::optional<Observed<std::vector<VisibleUnit>>> board,bench;
    std::optional<Observed<std::vector<std::string>>> trait_ids,augment_ids;
};
enum class ActionKind { buy,sell,move,roll,buy_xp,lock_shop,unlock_shop,equip,choose_augment,scout,end_turn };
struct LegalAction { std::uint32_t action_id; ActionKind kind; std::vector<std::uint32_t> args; };
struct PlayerObservation {
    Version contract_version; PatchRef patch; std::string contract_sha256,lobby_id;
    std::uint64_t observation_id; PlayerId player_id; RoundState round; OwnPlayer own;
    std::vector<PublicOpponent> opponents; std::vector<LegalAction> legal_actions;
};
struct ActionRequest { Version contract_version; std::string lobby_id; PlayerId player_id; std::uint64_t observation_id; std::uint32_t action_id; };
// Private state: must not be exposed to policy or observation serializer.
struct PrivatePlayer { PlayerId player_id; OwnPlayer state; std::optional<std::uint8_t> rank; };
struct PoolRecord { std::string champion_id; std::uint32_t total,available,reserved,owned; };
struct LobbySnapshot { RunIdentity identity; std::string lobby_id; RoundState round; std::vector<PrivatePlayer> players; std::vector<PoolRecord> pool; };
struct StepResult { bool accepted,terminated,truncated; std::optional<ErrorCode> error; std::optional<PlayerObservation> observation; };

// Boundary validators enforce representation/invariants, not Riot mechanics.
void validate(const RunIdentity&);
void validate(const DamageInput&);
void validate(const DamageResult&);
void validate(const TraceEvent&);
void validate(const CombatInput&);
void validate(const CombatResult&);
void validate(const TraceManifest&);
void validate(const PlayerObservation&);
void validate(const ActionRequest&);
void validate(const LobbySnapshot&);
void validate(const StepResult&);
}
