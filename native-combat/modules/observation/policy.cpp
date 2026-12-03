#include "policy.hpp"
#include "validation.hpp"

namespace a19 {
ActionMask legal_mask(const Observation& o) {
    detail::require(o.viewer>=0 && o.viewer<seats,"invalid viewer");
    detail::validate_phase(o.phase); detail::validate_rules(o.rules); detail::validate_own(o.own,o.rules);
    ActionMask m;
    if (o.own.hp==0 || o.phase==Phase::finished) return m;
    for(int i=0;i<seats;++i) m.scout[i]=i!=o.viewer && o.opponents[i].can_scout;
    if(o.phase!=Phase::planning) return m;
    m.roll=o.own.gold>=o.rules.roll_cost;
    m.xp=o.own.gold>=o.rules.xp_cost && o.own.level<o.rules.max_level;
    m.toggle_lock=true;
    std::array<bool,slots> occupied{};
    const auto& f=o.own.formation;
    for(int i=0;i<board_slots;++i) occupied[i]=f.board[i].has_value();
    for(int i=0;i<bench_slots;++i) occupied[board_slots+i]=f.bench[i].has_value();
    const bool bench_free=std::find(occupied.begin()+board_slots,occupied.end(),false)!=occupied.end();
    for(int i=0;i<shop_slots;++i) m.buy[i]=bench_free && o.own.shop[i] && o.own.gold>=o.own.shop[i]->price;
    const int deployed=detail::board_count(f);
    for(int from=0;from<slots;++from) if(occupied[from]) {
        m.sell[from]=true;
        for(int to=0;to<slots;++to) if(from!=to) {
            const bool adds_to_board=from>=board_slots && to<board_slots && !occupied[to];
            m.move[from][to]=!adds_to_board || deployed<o.own.level;
        }
    }
    return m;
}
}
