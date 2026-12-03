#include "economy.hpp"
#include <algorithm>
#include <limits>
#include <set>
#include <type_traits>
#include <utility>

namespace a16 {
namespace {
constexpr Amount max_amount = std::numeric_limits<Amount>::max();
constexpr Amount min_amount = std::numeric_limits<Amount>::min();
constexpr int max_star = 3;
static_assert(std::is_nothrow_move_assignable_v<State>);

bool add(Amount a, Amount b, Amount& result) {
    if (a < 0 || b < 0 || a > max_amount-b) return false;
    result=a+b; return true;
}
bool multiply(Amount a, Amount b, Amount& result) {
    if (a < 0 || b < 0 || (b != 0 && a > max_amount/b)) return false;
    result=a*b; return true;
}
bool valid_bonus(const std::vector<Bonus>& bonuses) {
    Amount previous=0;
    for(const auto& b:bonuses) {
        if(b.threshold<=previous || b.gold<0) return false;
        previous=b.threshold;
    }
    return true;
}
Amount bonus_for(const std::vector<Bonus>& bonuses, Amount streak) {
    Amount result=0;
    for(const auto& b:bonuses) { if(b.threshold>streak) break; result=b.gold; }
    return result;
}
bool allowed(const Config& c, const Item& item, int champion) {
    const auto it=c.items.find(item.kind);
    if(it==c.items.end() || !it->second.equippable) return false;
    const auto& list=it->second.allowed_champions;
    return !list || std::find(list->begin(),list->end(),champion)!=list->end();
}
std::vector<Unit>& units(State& s,Zone z) { return z==Zone::board?s.board:s.bench; }
Unit* find_unit(State& s,Id id) {
    for(auto group:{&s.board,&s.bench}) for(auto& u:*group) if(u.id==id) return &u;
    return nullptr;
}
void erase_unit(State& s,Id id) {
    for(auto group:{&s.board,&s.bench}) std::erase_if(*group,[id](const Unit& u){return u.id==id;});
}

// Candidate combine policy: board first, then ascending unit ID. All items
// follow the survivor; exceeding its capacity rejects the entire transaction.
Error combine(const Config& c, State& s, int champion) {
    for(int star=1;star<max_star;++star) {
        std::vector<std::pair<Zone,Id>> eligible;
        for(auto z:{Zone::board,Zone::bench}) for(const auto& u:units(s,z))
            if(u.champion==champion && u.star==star) eligible.emplace_back(z,u.id);
        if(eligible.size()<3) continue;
        if(eligible.size()!=3) return Error::invalid_state;
        std::sort(eligible.begin(),eligible.end(),[](const auto& a,const auto& b){
            if(a.first!=b.first) return a.first==Zone::board;
            return a.second<b.second;
        });
        std::vector<Item> merged;
        for(const auto& e:eligible) {
            const auto& items=find_unit(s,e.second)->items;
            if(items.size()>c.item_cap-merged.size()) return Error::capacity;
            merged.insert(merged.end(),items.begin(),items.end());
        }
        auto* survivor=find_unit(s,eligible[0].second);
        ++survivor->star;
        survivor->items=std::move(merged);
        erase_unit(s,eligible[1].second);
        erase_unit(s,eligible[2].second);
    }
    return Error::none;
}
Error apply(const Config& c,State& s,const Income& a,Receipt& receipt) {
    switch(a.outcome) {
        case Outcome::win:
            if(s.streak==max_amount) return Error::overflow;
            s.streak=s.streak>0?s.streak+1:1; break;
        case Outcome::loss:
            if(s.streak==-max_amount) return Error::overflow;
            s.streak=s.streak<0?s.streak-1:-1; break;
        case Outcome::reset: s.streak=0; break;
        default: return Error::invalid_action;
    }
    Amount cap=0;
    if(!add(c.interest_cap,s.interest_cap_bonus,cap)) return Error::overflow;
    receipt.interest=std::min(s.gold/c.interest_step,cap);
    receipt.streak_bonus=s.streak>0?bonus_for(c.win_streak,s.streak):bonus_for(c.loss_streak,-s.streak);
    if(!add(s.gold,c.base_income,s.gold) || !add(s.gold,receipt.interest,s.gold) ||
       !add(s.gold,receipt.streak_bonus,s.gold) ||
       (a.outcome==Outcome::win && !add(s.gold,c.win_gold,s.gold))) return Error::overflow;
    return Error::none;
}
Error apply(const Config& c,State& s,const Buy& a,Receipt&) {
    if(a.champion<=0) return Error::invalid_action;
    const auto it=c.champions.find(a.champion);
    if(it==c.champions.end() || !it->second.buy_price) return Error::unknown_rule;
    const Amount cost=*it->second.buy_price;
    if(s.gold<cost) return Error::insufficient_gold;
    if(s.next_unit_id==std::numeric_limits<Id>::max()) return Error::overflow;
    s.gold-=cost;
    s.bench.push_back({s.next_unit_id++,a.champion,1,{}});
    const auto error=combine(c,s,a.champion);
    if(error!=Error::none) return error;
    return s.bench.size()>c.bench_cap?Error::capacity:Error::none;
}
Error apply(const Config& c,State& s,const Sell& a,Receipt&) {
    const auto* u=find_unit(s,a.unit);
    if(!u) return Error::not_found;
    const auto price=c.champions.at(u->champion).sell_price[static_cast<std::size_t>(u->star-1)];
    if(!price) return Error::unknown_rule;
    if(u->items.size()>c.inventory_cap-s.inventory.size()) return Error::capacity;
    if(!add(s.gold,*price,s.gold)) return Error::overflow;
    s.inventory.insert(s.inventory.end(),u->items.begin(),u->items.end());
    erase_unit(s,a.unit);
    return Error::none;
}
Error apply(const Config& c,State& s,const BuyXp& a,Receipt&) {
    if(a.bundles<=0) return Error::invalid_action;
    if(s.level==c.board_caps.size()) return Error::xp_limit;
    Amount cost=0,gain=0;
    if(!multiply(a.bundles,c.xp_price,cost) || !multiply(a.bundles,c.xp_per_purchase,gain)) return Error::overflow;
    if(s.gold<cost) return Error::insufficient_gold;
    while(gain>0 && s.level<c.board_caps.size()) {
        const Amount needed=c.xp_to_next[s.level-1]-s.xp;
        if(gain<needed) { s.xp+=gain; gain=0; }
        else { gain-=needed; ++s.level; s.xp=0; }
    }
    if(gain!=0) return Error::xp_limit;
    s.gold-=cost;
    return Error::none;
}
Error apply(const Config& c,State& s,const Move& a,Receipt&) {
    if(a.destination!=Zone::board && a.destination!=Zone::bench) return Error::invalid_action;
    auto& dest=units(s,a.destination);
    if(std::any_of(dest.begin(),dest.end(),[&](const Unit& u){return u.id==a.unit;})) return Error::invalid_action;
    auto& src=units(s,a.destination==Zone::board?Zone::bench:Zone::board);
    auto it=std::find_if(src.begin(),src.end(),[&](const Unit& u){return u.id==a.unit;});
    if(it==src.end()) return Error::not_found;
    const auto cap=a.destination==Zone::board?c.board_caps[s.level-1]:c.bench_cap;
    if(dest.size()>=cap) return Error::capacity;
    dest.push_back(std::move(*it)); src.erase(it);
    return Error::none;
}
Error apply(const Config& c,State& s,const Equip& a,Receipt&) {
    auto* u=find_unit(s,a.unit);
    auto it=std::find_if(s.inventory.begin(),s.inventory.end(),[&](const Item& i){return i.id==a.item;});
    if(!u || it==s.inventory.end()) return Error::not_found;
    if(!allowed(c,*it,u->champion)) return Error::illegal_item;
    if(u->items.size()>=c.item_cap) return Error::capacity;
    u->items.push_back(*it); s.inventory.erase(it);
    return Error::none;
}
Error apply(const Config& c,State& s,const Unequip& a,Receipt&) {
    auto* u=find_unit(s,a.unit);
    if(!u) return Error::not_found;
    auto it=std::find_if(u->items.begin(),u->items.end(),[&](const Item& i){return i.id==a.item;});
    if(it==u->items.end()) return Error::not_found;
    if(!c.allow_unequip) return Error::illegal_item;
    if(s.inventory.size()>=c.inventory_cap) return Error::capacity;
    s.inventory.push_back(*it); u->items.erase(it);
    return Error::none;
}
} // namespace

bool valid_config(const Config& c) {
    if(c.version.empty() || c.interest_step<=0 || c.interest_cap<0 || c.base_income<0 || c.win_gold<0 ||
       c.xp_price<0 || c.xp_per_purchase<=0 || c.board_caps.empty() || c.xp_to_next.size()!=c.board_caps.size()-1 ||
       !std::is_sorted(c.board_caps.begin(),c.board_caps.end()) || !valid_bonus(c.win_streak) || !valid_bonus(c.loss_streak)) return false;
    for(auto xp:c.xp_to_next) if(xp<=0) return false;
    for(const auto& [id,r]:c.champions) {
        if(id<=0 || (r.buy_price && *r.buy_price<0)) return false;
        for(const auto& price:r.sell_price) if(price && *price<0) return false;
    }
    for(const auto& [kind,r]:c.items) {
        if(kind<=0) return false;
        if(r.allowed_champions) {
            std::set<int> seen;
            for(int id:*r.allowed_champions) if(!c.champions.contains(id) || !seen.insert(id).second) return false;
        }
    }
    return true;
}
bool valid_state(const Config& c,const State& s) {
    if(!valid_config(c) || s.gold<0 || s.xp<0 || s.streak==min_amount || s.interest_cap_bonus<0 || s.next_unit_id==0 ||
       s.level==0 || s.level>c.board_caps.size() || s.bench.size()>c.bench_cap || s.inventory.size()>c.inventory_cap) return false;
    if(s.board.size()>c.board_caps[s.level-1] || (s.level==c.board_caps.size()?s.xp!=0:s.xp>=c.xp_to_next[s.level-1])) return false;
    std::set<Id> unit_ids,item_ids;
    std::map<std::pair<int,int>,int> counts;
    const auto check_item=[&](const Item& i){return i.id!=0 && c.items.contains(i.kind) && item_ids.insert(i.id).second;};
    for(const auto& i:s.inventory) if(!check_item(i)) return false;
    for(auto group:{&s.board,&s.bench}) for(const auto& u:*group) {
        if(u.id==0 || u.id>=s.next_unit_id || !unit_ids.insert(u.id).second || !c.champions.contains(u.champion) ||
           u.star<1 || u.star>max_star || u.items.size()>c.item_cap) return false;
        if(u.star<max_star && ++counts[{u.champion,u.star}]>=3) return false;
        for(const auto& i:u.items) if(!check_item(i) || !allowed(c,i,u.champion)) return false;
    }
    return true;
}
Result transact(const Config& c,State& state,const Action& action) {
    if(!valid_config(c)) return {Error::invalid_config,std::nullopt};
    if(!valid_state(c,state)) return {Error::invalid_state,std::nullopt};
    if(action.valueless_by_exception()) return {Error::invalid_action,std::nullopt};
    State candidate=state;
    Receipt receipt;
    const Error error=std::visit([&](const auto& a){return apply(c,candidate,a,receipt);},action);
    if(error!=Error::none) return {error,std::nullopt};
    if(!valid_state(c,candidate)) return {Error::invalid_state,std::nullopt};
    receipt.gold_delta=candidate.gold-state.gold;
    state=std::move(candidate);
    return {Error::none,receipt};
}
} // namespace a16
