#pragma once
#include "policy.hpp"
#include <algorithm>
#include <stdexcept>

namespace a19::detail {
inline void require(bool condition, const char* message) {
    if (!condition) throw std::invalid_argument(message);
}
inline void validate_phase(Phase p) {
    require(p==Phase::planning || p==Phase::combat || p==Phase::finished,"invalid phase");
}
inline void validate_rules(const Rules& r) {
    require(r.roll_cost>0 && r.xp_cost>0 && r.max_level>=1 && r.max_level<=board_slots,"invalid public rules");
    for (auto n:r.nominal_pool) require(!n || *n>=0,"invalid nominal pool");
}
inline bool valid_champion(int c) { return c>=1 && c<=catalog_size; }
inline int board_count(const Formation& f) {
    return int(std::count_if(f.board.begin(),f.board.end(),[](const auto& u){return u.has_value();}));
}
inline void validate_formation(const Formation& f) {
    const auto check=[](const auto& units) {
        for (const auto& u:units) if(u) {
            require(valid_champion(u->champion) && u->stars>=1 && u->stars<=3,"invalid visible unit");
            for(int item:u->items) require(item>=0,"invalid visible item");
        }
    };
    check(f.board); check(f.bench);
    for(int count:f.traits) require(count>=0,"invalid visible trait");
}
inline void validate_own(const Own& own,const Rules& r) {
    require(own.gold>=0 && own.hp>=0 && own.level>=1 && own.level<=r.max_level && own.xp>=0,"invalid own resource");
    validate_formation(own.formation);
    require(board_count(own.formation)<=own.level,"invalid own board capacity");
    for(const auto& s:own.shop) if(s) require(valid_champion(s->champion) && s->price>0,"invalid own offer");
}
}
