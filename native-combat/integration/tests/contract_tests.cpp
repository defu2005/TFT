#include "core/legacy.hpp"
#include "contracts/v1/types.hpp"
#include "integration/registry.hpp"
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
using namespace tft;
namespace v1 = contracts::v1;
namespace {
void check(bool ok, const char* why) { if (!ok) throw std::runtime_error(why); }
template<class F> void rejects(v1::ErrorCode code, F fn) {
    try { fn(); } catch (const v1::ContractError& e) { check(e.code() == code, "wrong contract error"); return; }
    throw std::runtime_error("expected contract rejection");
}
v1::RunIdentity identity() {
    return {v1::version, {"synthetic", "test", std::string(64, 'a')}, std::string(64, 'b'),
            "candidate-test", std::string(64, 'c'), std::string(64, 'd'), 42};
}
void duel(const std::string& dir) {
    auto scenario = legacy::load(dir + "/synthetic-duel.tsv");
    std::ostringstream out; auto result = legacy::run(scenario, 1, 30000, &out);
    check(result.winner == 0 && result.end_ms == 1200, "wrong duel result");
    std::istringstream rows(out.str()); std::string row; int count = 0;
    while (std::getline(rows, row)) {
        if (row.find("\tattack_hit\t1\t2\t") == std::string::npos) continue;
        const std::string expected = count == 0 ? "200\tattack_hit\t1\t2\t100000\t50000\t20000\t70000\t40000\t0\t0\t0\t0" :
            "1200\tattack_hit\t1\t2\t100000\t50000\t0\t40000\t0\t0\t0\t0\t0";
        check(row == expected, "duel hit mismatch"); ++count;
    }
    check(count == 2, "expected exactly two hits by unit 1");
}
void seed(const std::string& dir) {
    auto scenario = legacy::load(dir + "/synthetic-7v7.tsv");
    std::ostringstream a, b; auto ra = legacy::run(scenario, 42, 30000, &a); auto rb = legacy::run(scenario, 42, 30000, &b);
    check(!a.str().empty() && a.str() == b.str() && ra.digest == rb.digest && ra.events == rb.events && ra.winner == rb.winner, "seed not reproducible");
    auto silent = legacy::run(scenario, 42, 30000); check(silent.digest == ra.digest, "trace affects state");
}
void invalid_version() {
    v1::require_version({1,0});
    rejects(v1::ErrorCode::unsupported_version, [] { v1::require_version({2,0}); });
    rejects(v1::ErrorCode::unsupported_version, [] { v1::require_version({1,1}); });
}
void damage_balance() {
    v1::DamageInput in{1,2,v1::DamageKind::physical,100000,100,false,14000,10000,10000,70000,20000};
    v1::validate(in);
    auto bad = in; bad.base_mhp = -1; rejects(v1::ErrorCode::invalid_input, [&] { v1::validate(bad); });
    bad = in; bad.base_mhp = v1::max_amount + 1; rejects(v1::ErrorCode::invalid_input, [&] { v1::validate(bad); });
    v1::DamageResult hit{100000,50000,std::nullopt,20000,70000,40000,-30000,0,20000,0};
    v1::validate(hit); hit.hp_delta_mhp = -50000; rejects(v1::ErrorCode::invalid_input, [&] { v1::validate(hit); });
    hit.hp_delta_mhp = -30000; hit.overkill_mhp = 1; rejects(v1::ErrorCode::invalid_input, [&] { v1::validate(hit); });
}
void combat_input() {
    v1::CombatUnit a{}; a.unit_id=1; a.team=0; a.champion_id="synthetic-a"; a.stars=1; a.cell={0,0}; a.hp_m=a.max_hp_m=100000; a.range=1; a.attack_period_ms=1000; a.move_ms=200; a.crit_mult_bp=14000;
    auto b=a; b.unit_id=2; b.team=1; b.cell={1,0};
    v1::CombatInput input{identity(),7,8,30000,{a,b}}; v1::validate(input);
    auto bad=input; bad.units[1].unit_id=1; rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(bad);});
    bad=input; bad.units[1].cell=a.cell; rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(bad);});
    bad=input; bad.units[1].hp_m=-1; rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(bad);});
    bad=input; bad.identity.input_sha256="unknown"; rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(bad);});
    bad=input; bad.units[0].champion_id="bad id"; rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(bad);});
}
void outcome() {
    v1::CombatResult r{v1::Outcome::timeout,std::nullopt,30000,20,{},std::nullopt}; v1::validate(r);
    r.winner=0; rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(r);});
    r.outcome=v1::Outcome::victory; r.survivors={{1,0,1,0,0,{0,0}}}; v1::validate(r);
    r.winner.reset(); rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(r);});
    r.outcome=v1::Outcome::unsupported; rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(r);});
    r.survivors.clear(); r.error_detail="unimplemented ability"; v1::validate(r);
}
void observation() {
    v1::PlayerObservation o{}; o.contract_version=v1::version; o.patch=identity().patch; o.contract_sha256=std::string(64,'b'); o.lobby_id="synthetic"; o.observation_id=7; o.player_id=0; o.round={2,1,v1::Phase::planning,100,1000}; o.own={100,5,0,37,false,{},{},{},{},{},{}};
    v1::PublicOpponent p{}; p.player_id=1; p.gold_band=v1::Observed<v1::GoldBand>{90,{30,39}}; o.opponents.push_back(p);
    o.legal_actions={{0,v1::ActionKind::roll,{}}}; v1::validate(o);
    auto bad=o; bad.opponents[0].gold_band->value.upper=29; rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(bad);});
    bad=o; bad.opponents[0].gold_band->observed_at_ms=101; rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(bad);});
    bad=o; bad.opponents[0].player_id=0; rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(bad);});
    bad=o; bad.legal_actions.push_back({0,v1::ActionKind::end_turn,{}}); rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(bad);});
    bad=o; bad.legal_actions[0].args={1}; rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(bad);});
}
void trace_event() {
    v1::TraceEvent e{};e.event_id=1;e.key={200,0,1};e.kind=v1::EventKind::damage;e.actor=1;e.target=2;
    rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(e);});
    e.damage_kind=v1::DamageKind::physical;e.damage=v1::DamageResult{100000,50000,std::nullopt,20000,70000,40000,-30000,0,20000,0};v1::validate(e);
    e.target.reset();rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(e);});
    e.target=2;e.cause_event_id=1;rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(e);});
    v1::TraceManifest m{identity(),std::string(64,'e'),1,{v1::Outcome::timeout,std::nullopt,30000,20,{},std::nullopt}};v1::validate(m);
    m.trace_sha256="missing";rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(m);});
}
void lobby() {
    v1::LobbySnapshot l{identity(),"synthetic",{2,1,v1::Phase::planning,100,1000},{},{{"synthetic-a",10,8,1,1}}};
    for(unsigned i=0;i<8;++i)l.players.push_back({static_cast<v1::PlayerId>(i),{100,5,0,37,false,{},{},{},{},{},{}},std::nullopt});
    v1::validate(l);l.pool[0].available=9;rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(l);});
    l.pool[0].available=8;l.players[7].player_id=0;rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(l);});
    v1::ActionRequest req{v1::version,"synthetic",0,7,0};v1::validate(req);req.player_id=8;rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(req);});
    v1::StepResult step{true,false,false,std::nullopt,std::nullopt};v1::validate(step);
    step.terminated=step.truncated=true;rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(step);});
    step.terminated=step.truncated=false;step.error=v1::ErrorCode::invalid_input;rejects(v1::ErrorCode::invalid_input,[&]{v1::validate(step);});
}
void registry() {
    auto list=integration::adapters(); check(!list.empty(), "empty registry");
    check(integration::find_adapter("legacy.v01")->state==integration::AdapterState::legacy_only,"legacy not identified");
    rejects(v1::ErrorCode::adapter_not_ready,[]{integration::require_v1_adapter("combat.v1",v1::version);});
    rejects(v1::ErrorCode::adapter_not_ready,[]{integration::require_v1_adapter("legacy.v01",v1::version);});
    rejects(v1::ErrorCode::unknown_adapter,[]{integration::require_v1_adapter("not-an-adapter",v1::version);});
    rejects(v1::ErrorCode::unsupported_version,[]{integration::require_v1_adapter("combat.v1",{2,0});});
}
void invalid_limit(const std::string& dir) {
    auto scenario=legacy::load(dir+"/synthetic-duel.tsv"); bool threw=false;
    try { (void)legacy::run(scenario,1,0); } catch(const std::runtime_error&) { threw=true; }
    check(threw,"invalid direct library limit accepted");
}
}
int main(int argc, char** argv) {
    try {
        check(argc==3,"usage: contract_tests TEST FIXTURE_DIR"); const std::string test=argv[1], dir=argv[2];
        if(test=="test_v01_duel") duel(dir); else if(test=="test_v01_seed") seed(dir);
        else if(test=="test_contract_invalid_version") invalid_version(); else if(test=="test_damage_balance") damage_balance();
        else if(test=="test_combat_input") combat_input(); else if(test=="test_outcome") outcome();
        else if(test=="test_observation") observation(); else if(test=="test_trace_event") trace_event(); else if(test=="test_lobby") lobby(); else if(test=="test_registry") registry();
        else if(test=="test_invalid_limit") invalid_limit(dir); else throw std::runtime_error("unknown test");
        return 0;
    } catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}
