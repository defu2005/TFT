#include "contracts/v1/types.hpp"
#include <algorithm>
#include <set>
#include <string>

namespace tft::contracts::v1 {
namespace {
void need(bool ok, const char* why) { if(!ok) throw ContractError(ErrorCode::invalid_input,why); }
bool hash_ok(const std::string& s) { return s.size()==64 && std::all_of(s.begin(),s.end(),[](char c){return (c>='0'&&c<='9')||(c>='a'&&c<='f');}); }
bool alnum_ascii(char c){return (c>='A'&&c<='Z')||(c>='a'&&c<='z')||(c>='0'&&c<='9');}
bool id_ok(const std::string& s) {return !s.empty()&&s.size()<=128&&alnum_ascii(s.front())&&std::all_of(s.begin(),s.end(),[](char c){return alnum_ascii(c)||std::string_view("_.:/+-").find(c)!=std::string_view::npos;});}
bool amount(AmountMilli x) {return x>=0&&x<=max_amount;}
bool resistance(std::int32_t x) {return x>=-10000&&x<=10000;}
bool cell_ok(Cell c) {return c.col>=0&&c.col<32&&c.row>=0&&c.row<32;}
bool team_ok(TeamId t) {return t<2;}
bool player_ok(PlayerId p) {return p<8;}
bool damage_kind(DamageKind k) {return k==DamageKind::physical||k==DamageKind::magic||k==DamageKind::true_damage;}
void patch(const PatchRef& p) {need(id_ok(p.set)&&id_ok(p.patch)&&hash_ok(p.patch_sha256),"invalid patch identity");}
void ids(const std::vector<std::string>& v) {need(v.size()<=256&&std::all_of(v.begin(),v.end(),id_ok),"invalid content IDs");}
void health(const HealthChange& h) {need(amount(h.before_mhp)&&amount(h.after_mhp)&&h.delta_mhp==h.after_mhp-h.before_mhp,"invalid HP change");}
void round(const RoundState& r) {need(r.stage<=255&&r.round<=255&&static_cast<unsigned>(r.phase)<=static_cast<unsigned>(Phase::finished)&&r.now_ms>=0&&r.now_ms<=r.deadline_ms&&r.deadline_ms<=max_lobby_ms,"invalid round");}
void units(const std::vector<VisibleUnit>& v,bool own) {
    std::set<UnitId> seen; std::set<std::uint32_t> slots;
    need(v.size()<=256,"too many visible units");
    for(const auto& u:v){need(id_ok(u.champion_id)&&u.stars>=1&&u.stars<=9&&u.slot<=1023&&seen.insert(u.unit_id).second&&slots.insert(u.slot).second,"invalid visible unit");if(u.item_ids)ids(*u.item_ids);else need(!own,"own items unknown");}
}
void own(const OwnPlayer& p) {
    need(p.hp>=0&&p.hp<=1000000&&p.level>=1&&p.level<=255&&p.xp<=1000000000&&p.gold<=1000000000,"invalid own state");
    units(p.board,true);units(p.bench,true);std::set<UnitId> seen;for(const auto& u:p.board)seen.insert(u.unit_id);for(const auto& u:p.bench)need(seen.insert(u.unit_id).second,"unit in both board and bench");
    std::set<std::uint32_t> slots;need(p.shop.size()<=256&&p.inventory.size()<=256,"too many slots");
    for(const auto& s:p.shop)need(s.slot<=1023&&s.cost<=1000000000&&id_ok(s.champion_id)&&slots.insert(s.slot).second,"invalid shop slot");
    slots.clear();for(const auto& i:p.inventory)need(i.slot<=1023&&id_ok(i.item_id)&&slots.insert(i.slot).second,"invalid inventory slot");
    ids(p.augment_ids);ids(p.augment_choices);
}
template<class T,class F> void observed(const std::optional<Observed<T>>& o, TimeMs now, F f) {if(o){need(o->observed_at_ms>=0&&o->observed_at_ms<=now,"observation from future");f(o->value);}}
void action(const LegalAction& a,PlayerId self) {
    const auto& x=a.args;
    auto slot=[&](std::size_t i){return x[i]<=1023;};
    auto zone=[&](std::size_t i){return x[i]<=1;};
    switch(a.kind){
    case ActionKind::buy: case ActionKind::choose_augment: need(x.size()==1&&slot(0),"invalid action args");break;
    case ActionKind::scout: need(x.size()==1&&x[0]<8&&x[0]!=self,"invalid scout args");break;
    case ActionKind::sell: need(x.size()==2&&zone(0)&&slot(1),"invalid sell args");break;
    case ActionKind::move: need(x.size()==4&&zone(0)&&slot(1)&&zone(2)&&slot(3),"invalid move args");break;
    case ActionKind::equip: need(x.size()==3&&slot(0)&&zone(1)&&slot(2),"invalid equip args");break;
    case ActionKind::roll:case ActionKind::buy_xp:case ActionKind::lock_shop:case ActionKind::unlock_shop:case ActionKind::end_turn: need(x.empty(),"unexpected action args");break;
    default: need(false,"unknown action kind");
    }
}
}
void require_version(Version v){if(v!=version)throw ContractError(ErrorCode::unsupported_version,"unsupported contract version (requires 1.0)");}
void validate(const RunIdentity& i){require_version(i.contract_version);patch(i.patch);need(hash_ok(i.contract_sha256)&&id_ok(i.model_version)&&hash_ok(i.config_sha256)&&hash_ok(i.input_sha256),"invalid run identity");}
void validate(const DamageInput& d){need(damage_kind(d.kind)&&amount(d.base_mhp)&&resistance(d.resistance)&&d.crit_multiplier_bp>=10000&&d.crit_multiplier_bp<=100000&&d.amplification_bp<=100000&&d.reduction_bp<=10000&&amount(d.hp_before_mhp)&&amount(d.shield_before_mhp),"invalid damage input");}
void validate(const DamageResult& d){
    need(amount(d.raw_mhp)&&amount(d.mitigated_mhp)&&(!d.displayed_mhp||amount(*d.displayed_mhp))&&amount(d.absorbed_mhp)&&amount(d.hp_before_mhp)&&amount(d.hp_after_mhp)&&amount(d.overkill_mhp)&&amount(d.shield_before_mhp)&&amount(d.shield_after_mhp),"invalid damage amount");
    need(d.hp_after_mhp<=d.hp_before_mhp&&d.hp_delta_mhp==d.hp_after_mhp-d.hp_before_mhp&&d.shield_after_mhp<=d.shield_before_mhp&&d.absorbed_mhp==d.shield_before_mhp-d.shield_after_mhp&&d.mitigated_mhp==d.absorbed_mhp-d.hp_delta_mhp+d.overkill_mhp&&(!d.overkill_mhp||d.hp_after_mhp==0),"damage accounting mismatch");
}
void validate(const TraceEvent& e){
    need(e.key.time_ms>=0&&e.key.time_ms<=max_combat_ms&&static_cast<unsigned>(e.kind)<=static_cast<unsigned>(EventKind::death),"invalid trace event");
    need(!e.cause_event_id||*e.cause_event_id<e.event_id,"cause must precede event");
    need(e.damage.has_value()==e.damage_kind.has_value()&&(e.kind!=EventKind::damage||e.damage.has_value()),"damage kind/payload mismatch");
    if(e.damage){need(e.target.has_value()&&damage_kind(*e.damage_kind)&&!e.health,"invalid damage event");validate(*e.damage);}
    if(e.health){need(e.target.has_value(),"health change requires target");health(*e.health);}
    need((!e.actor_mana_m||amount(*e.actor_mana_m))&&(!e.target_mana_m||amount(*e.target_mana_m))&&(!e.actor_cell||cell_ok(*e.actor_cell))&&(!e.target_cell||cell_ok(*e.target_cell))&&(!e.effect_id||id_ok(*e.effect_id)),"invalid trace payload");
}
void validate(const CombatInput& in){
    validate(in.identity);need(in.board_cols>=1&&in.board_cols<=32&&in.board_rows>=1&&in.board_rows<=32&&in.max_ms>=1&&in.max_ms<=max_combat_ms&&in.units.size()>=2&&in.units.size()<=256,"invalid combat dimensions");
    std::set<UnitId> unit_ids;std::set<Cell> cells;bool teams[2]{};
    for(const auto& u:in.units){
        need(team_ok(u.team)&&unit_ids.insert(u.unit_id).second&&cell_ok(u.cell)&&static_cast<std::uint32_t>(u.cell.col)<in.board_cols&&static_cast<std::uint32_t>(u.cell.row)<in.board_rows&&cells.insert(u.cell).second,"duplicate or invalid combat unit");teams[u.team]=true;
        need(id_ok(u.champion_id)&&u.stars>=1&&u.stars<=9&&amount(u.hp_m)&&amount(u.max_hp_m)&&u.hp_m>0&&u.hp_m<=u.max_hp_m&&amount(u.shield_m)&&amount(u.ad_m)&&resistance(u.armor)&&resistance(u.mr),"invalid combat stats");
        need(u.range>=1&&u.range<=64&&u.attack_period_ms>=1&&u.attack_period_ms<=max_combat_ms&&u.windup_ms>=0&&u.windup_ms<u.attack_period_ms&&u.move_ms>=1&&u.move_ms<=max_combat_ms&&u.crit_bp<=10000&&u.crit_mult_bp>=10000&&u.crit_mult_bp<=100000,"invalid combat timing");
        need(amount(u.mana_m)&&amount(u.mana_cap_m)&&u.mana_m<=u.mana_cap_m&&amount(u.mana_attack_m)&&amount(u.mana_hit_m)&&(!u.ability_id||id_ok(*u.ability_id)),"invalid mana or ability");ids(u.item_ids);ids(u.trait_ids);ids(u.effect_ids);
    }
    need(teams[0]&&teams[1],"both teams required");
}
void validate(const CombatResult& r){
    need(static_cast<unsigned>(r.outcome)<=static_cast<unsigned>(Outcome::event_budget)&&r.end_ms>=0&&r.end_ms<=max_combat_ms&&r.processed_events<=max_events&&r.survivors.size()<=256,"invalid combat result");
    bool error=r.outcome==Outcome::invalid_input||r.outcome==Outcome::unsupported||r.outcome==Outcome::event_budget;
    need(error==r.error_detail.has_value()&&(!r.error_detail||!r.error_detail->empty()),"missing or unexpected error detail");
    need((r.outcome==Outcome::victory)==r.winner.has_value()&&(!r.winner||team_ok(*r.winner)),"winner only valid for victory");
    need(!error||r.survivors.empty(),"error cannot expose partial survivor result");
    std::set<UnitId> seen;std::set<Cell> cells;
    for(const auto& u:r.survivors)need(team_ok(u.team)&&seen.insert(u.unit_id).second&&cell_ok(u.cell)&&cells.insert(u.cell).second&&amount(u.hp_m)&&u.hp_m>0&&amount(u.shield_m)&&amount(u.mana_m)&&(!r.winner||u.team==*r.winner),"invalid survivor");
    need(!r.winner||!r.survivors.empty(),"victory requires survivor");
}
void validate(const TraceManifest& m){validate(m.identity);validate(m.result);need(hash_ok(m.trace_sha256),"invalid trace hash");}
void validate(const PlayerObservation& o){
    require_version(o.contract_version);patch(o.patch);need(hash_ok(o.contract_sha256)&&id_ok(o.lobby_id)&&player_ok(o.player_id)&&o.opponents.size()<=7&&o.legal_actions.size()<=65536,"invalid player observation");round(o.round);own(o.own);
    std::set<PlayerId> players;for(const auto& p:o.opponents){
        need(player_ok(p.player_id)&&p.player_id!=o.player_id&&players.insert(p.player_id).second,"invalid opponent identity");
        observed(p.hp,o.round.now_ms,[](auto v){need(v>=0&&v<=1000000,"invalid opponent HP");});
        observed(p.level,o.round.now_ms,[](auto v){need(v>=1&&v<=255,"invalid opponent level");});
        observed(p.gold_band,o.round.now_ms,[](const GoldBand& b){need(b.lower<=1000000000&&(!b.upper||(*b.upper>=b.lower&&*b.upper<=1000000000)),"invalid gold band");});
        observed(p.board,o.round.now_ms,[](const auto& v){units(v,false);});observed(p.bench,o.round.now_ms,[](const auto& v){units(v,false);});
        observed(p.trait_ids,o.round.now_ms,ids);observed(p.augment_ids,o.round.now_ms,ids);
    }
    std::set<std::uint32_t> actions;for(const auto& a:o.legal_actions){need(actions.insert(a.action_id).second,"duplicate legal action ID");action(a,o.player_id);}
}
void validate(const ActionRequest& r){require_version(r.contract_version);need(id_ok(r.lobby_id)&&player_ok(r.player_id),"invalid action request");}
void validate(const LobbySnapshot& l){
    validate(l.identity);need(id_ok(l.lobby_id)&&l.players.size()==8&&l.pool.size()<=4096,"invalid lobby");round(l.round);std::set<PlayerId> players;std::set<std::uint8_t> ranks;std::set<std::string> champions;
    for(const auto& p:l.players){need(player_ok(p.player_id)&&players.insert(p.player_id).second&&(!p.rank||(*p.rank>=1&&*p.rank<=8&&ranks.insert(*p.rank).second)),"invalid private player");own(p.state);}
    for(const auto& p:l.pool)need(id_ok(p.champion_id)&&champions.insert(p.champion_id).second&&p.total==std::uint64_t(p.available)+p.reserved+p.owned,"pool conservation mismatch");
}
void validate(const StepResult& s){need(!(s.terminated&&s.truncated)&&s.accepted!=s.error.has_value()&&(!s.error||static_cast<unsigned>(*s.error)<=static_cast<unsigned>(ErrorCode::event_budget)),"invalid step result");if(s.observation)validate(*s.observation);}
}
