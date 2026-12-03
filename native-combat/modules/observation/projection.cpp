#include "mock.hpp"
#include "validation.hpp"

namespace a19::mock {
namespace {
using detail::require;
GoldBand normal_band(Gold gold) {
    require(gold>=0,"invalid visible gold");
    if(gold>=50) return {50,std::nullopt};
    const Gold lo=(gold/10)*10;
    return {lo,lo+9};
}
void validate_history(const Observation& old,const View& v) {
    require(old.viewer==v.viewer && old.episode==v.episode && old.now<v.now,"invalid observation history identity or time");
    const auto check_time=[&](const auto& field) { require(!field || field->at<=old.now,"future observation history"); };
    for(const auto& p:old.opponents) {
        check_time(p.hp); check_time(p.level); check_time(p.gold_band); check_time(p.scout);
        if(p.hp) require(p.hp->value>=0,"invalid historical HP");
        if(p.level) require(p.level->value>=1 && p.level->value<=board_slots,"invalid historical level");
        if(p.gold_band) {
            const auto& b=p.gold_band->value;
            require(b.lower>=0 && b.lower<=50 && b.lower%10==0,"invalid historical gold band");
            require(b==normal_band(b.lower),"invalid historical gold band");
        }
        if(p.scout) detail::validate_formation(p.scout->value);
    }
    require(old.opponents[v.viewer]==Opponent{},"invalid own opponent history");
}
void count_formation(const Formation& f,std::array<PoolEstimate,catalog_size>& pool) {
    // At most 8*37*9 copies per champion: bounded independently of hidden data.
    constexpr std::array<int,3> copies{1,3,9};
    const auto count=[&](const auto& units) {
        for(const auto& u:units) if(u) pool[u->champion-1].observed_copies+=copies[u->stars-1];
    };
    count(f.board); count(f.bench);
}
}
Observation project(const World& world,const View& v,const Observation* previous) {
    require(v.viewer>=0 && v.viewer<seats,"invalid viewer");
    detail::validate_phase(v.phase); detail::validate_rules(v.rules);
    detail::validate_own(world.players[v.viewer],v.rules);
    if(previous) validate_history(*previous,v);
    Observation o;
    o.viewer=v.viewer; o.episode=v.episode; o.now=v.now; o.phase=v.phase; o.rules=v.rules;
    o.own=world.players[v.viewer];
    count_formation(o.own.formation,o.pool);
    for(int i=0;i<seats;++i) {
        if(i==v.viewer) continue;
        const auto& s=v.sight[i];
        require(!s.observe_scout || s.can_scout,"scout unavailable");
        require(s.gold==GoldSignal::unknown || s.gold==GoldSignal::normal_visible_interest,"invalid gold signal");
        auto& p=o.opponents[i];
        if(previous) p=previous->opponents[i];
        p.can_scout=s.can_scout;
        const auto& actual=world.players[i];
        // Read only the explicitly observable slice; never validate unrelated hidden fields.
        if(s.hp) { require(actual.hp>=0,"invalid visible HP"); p.hp=Timed<int>{actual.hp,v.now}; }
        if(s.level) { require(actual.level>=1 && actual.level<=v.rules.max_level,"invalid visible level"); p.level=Timed<int>{actual.level,v.now}; }
        if(s.gold==GoldSignal::normal_visible_interest) p.gold_band=Timed<GoldBand>{normal_band(actual.gold),v.now};
        if(s.observe_scout) {
            detail::validate_formation(actual.formation);
            p.scout=Timed<Formation>{actual.formation,v.now};
            count_formation(p.scout->value,o.pool);
        }
    }
    for(int i=0;i<catalog_size;++i) {
        const auto nominal=v.rules.nominal_pool[i];
        const int observed=o.pool[i].observed_copies;
        if(nominal && *nominal>=observed) o.pool[i].nominal_minus_observed=*nominal-observed;
    }
    return o;
}
}
