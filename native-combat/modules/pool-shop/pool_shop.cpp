#include "pool_shop.hpp"
#include <algorithm>
#include <limits>
#include <stdexcept>
#include <tuple>
#include <utility>

namespace a17 {
namespace {
std::uint64_t next(Seed& s) {
    auto z = (s += 0x9e3779b97f4a7c15ULL);
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
    return z ^ (z >> 31);
}
std::uint64_t bounded(Seed& s, std::uint64_t n) {
    // Rejection sampling, no modulo bias. Called only with n > 0.
    const auto threshold = (std::uint64_t{0} - n) % n;
    std::uint64_t r;
    do { r = next(s); } while (r < threshold);
    return r % n;
}
}
Pool::Pool(Config config, std::array<Start, players> starts, Seed seed)
    : config_(std::move(config)) {
    if (config_.roster.empty() || config_.roster.size() > 4096 || config_.odds_bp.empty() || !config_.roll_price)
        throw std::invalid_argument("invalid roster, odds or roll price");
    std::sort(config_.roster.begin(), config_.roster.end(), [](auto a, auto b) { return a.id < b.id; });
    for (const auto& c : config_.roster) {
        if (!c.id || c.tier < 1 || c.tier > tiers || !c.price ||
            (!available_.empty() && config_.roster[available_.size()-1].id == c.id))
            throw std::invalid_argument("invalid champion or duplicate ID");
        available_.push_back(c.copies); // Explicit zero supply is distinct from missing champion.
    }
    for (const auto& [level, odds] : config_.odds_bp) {
        std::uint64_t sum = 0;
        for (auto w : odds) sum += w;
        if (!level || sum != 10000) throw std::invalid_argument("invalid level odds");
    }
    for (std::size_t i=0;i<players;++i) {
        if (!config_.odds_bp.contains(starts[i].level)) throw std::invalid_argument("unknown initial level");
        p_[i].resources = starts[i];
        p_[i].owned.resize(available_.size());
        p_[i].rng = next(seed); // private per-player stream, no future offers sampled
    }
}
std::size_t Pool::index(Id id) const {
    auto it = std::lower_bound(config_.roster.begin(), config_.roster.end(), id,
        [](const Champion& c, Id v){ return c.id < v; });
    if (it == config_.roster.end() || it->id != id) return config_.roster.size();
    return static_cast<std::size_t>(it - config_.roster.begin());
}
View Pool::observe(std::size_t player) const {
    if (player >= players) throw std::out_of_range("player");
    const auto& p = p_[player];
    View v{p.alive,p.locked,p.resources.level,p.resources.gold,p.resources.capacity,p.revision,p.shop,{}};
    for (std::size_t i=0;i<p.owned.size();++i) if (p.owned[i]) v.owned.emplace(config_.roster[i].id,p.owned[i]);
    return v;
}
void Pool::release(Player& p) {
    for (auto& offer : p.shop) if (offer) { ++available_[index(*offer)]; offer.reset(); }
}
void Pool::draw(Player& p) {
    release(p);
    const auto& odds = config_.odds_bp.at(p.resources.level);
    for (auto& offer : p.shop) {
        auto roll = bounded(p.rng,10000);
        std::size_t tier = 0;
        while (roll >= odds[tier]) { roll -= odds[tier]; ++tier; }
        std::uint64_t total = 0;
        for (std::size_t i=0;i<available_.size();++i) if (config_.roster[i].tier == tier+1) total += available_[i];
        if (!total) continue; // exhausted chosen tier: blank; no fallback or extra draw
        auto pick = bounded(p.rng,total);
        for (std::size_t i=0;i<available_.size();++i) if (config_.roster[i].tier == tier+1) {
            if (pick < available_[i]) { --available_[i]; offer = config_.roster[i].id; break; }
            pick -= available_[i];
        }
    }
    ++p.revision;
}
Error Pool::apply(const Action& a) {
    if (a.player >= players) return Error::invalid_player;
    auto& p = p_[a.player];
    if (!p.alive) return Error::eliminated;
    auto& r = p.resources;
    switch(a.kind) {
    case Kind::refresh:
    case Kind::reroll:
        if (p.locked) return a.kind==Kind::refresh ? Error::ok : Error::locked;
        if (a.kind==Kind::reroll && r.gold < config_.roll_price) return Error::insufficient_gold;
        if (p.revision == std::numeric_limits<std::uint64_t>::max()) return Error::overflow;
        if (a.kind==Kind::reroll) r.gold -= config_.roll_price;
        draw(p); return Error::ok;
    case Kind::lock: p.locked=true; return Error::ok;
    case Kind::unlock: p.locked=false; return Error::ok;
    case Kind::buy: {
        if (a.slot >= slots) return Error::invalid_slot;
        if (a.revision != p.revision) return Error::stale_offer;
        if (!p.shop[a.slot]) return Error::empty_slot;
        if (*p.shop[a.slot] != a.id) return Error::stale_offer;
        auto i=index(a.id);
        if (r.gold < config_.roster[i].price) return Error::insufficient_gold;
        std::uint64_t owned=0;
        for(auto n:p.owned) owned+=n;
        if (owned>=r.capacity) return Error::capacity;
        r.gold-=config_.roster[i].price;
        ++p.owned[i]; p.shop[a.slot].reset(); return Error::ok;
    }
    case Kind::sell: {
        auto i=index(a.id);
        if (i==available_.size()) return Error::unknown_champion;
        if (!a.count) return Error::invalid_count;
        if (p.owned[i]<a.count) return Error::insufficient_owned;
        auto value=std::uint64_t{a.count}*config_.roster[i].price;
        if (value>std::numeric_limits<Gold>::max()-r.gold) return Error::overflow;
        p.owned[i]-=a.count; available_[i]+=a.count; r.gold+=static_cast<Gold>(value); return Error::ok;
    }
    case Kind::eliminate:
        release(p);
        for(std::size_t i=0;i<p.owned.size();++i){ available_[i]+=p.owned[i]; p.owned[i]=0; }
        p.alive=false; p.locked=false; return Error::ok;
    case Kind::set_level:
        if(!config_.odds_bp.contains(a.level)) return Error::unknown_level;
        r.level=a.level; return Error::ok;
    }
    throw std::invalid_argument("unknown action kind");
}
std::vector<Outcome> Pool::apply_batch(std::vector<Action> actions) {
    auto key=[](const Action& a){return std::pair{a.player,a.sequence};};
    std::sort(actions.begin(),actions.end(),[&](const auto& a,const auto& b){return key(a)<key(b);});
    for(std::size_t i=0;i<actions.size();++i) {
        if(i && key(actions[i-1])==key(actions[i])) throw std::invalid_argument("duplicate batch key");
        if(actions[i].kind<Kind::refresh || actions[i].kind>Kind::set_level) throw std::invalid_argument("unknown action kind");
    }
    std::vector<Outcome> out; out.reserve(actions.size());
    for(const auto& a:actions) out.push_back({a.player,a.sequence,apply(a)});
    return out;
}
Ledger Pool::audit(Id id) const {
    auto i=index(id);
    if(i==available_.size()) throw std::out_of_range("unknown champion");
    Ledger l{available_[i],0,0,config_.roster[i].copies};
    for(const auto& p:p_){l.owned+=p.owned[i];for(const auto& x:p.shop) if(x==id) ++l.reserved;}
    return l;
}
bool Pool::conserved() const {
    for(const auto& c:config_.roster){auto l=audit(c.id);if(l.available+l.reserved+l.owned!=l.total) return false;}
    return true;
}
}
