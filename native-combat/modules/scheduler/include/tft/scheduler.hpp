#pragma once
#include <array>
#include <charconv>
#include <cstdint>
#include <limits>
#include <map>
#include <optional>
#include <queue>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace tft::a08 {
// Local candidate API only. No dependency on A00's eventual shared contract.
using Time = std::int64_t;
using U64 = std::uint64_t;
enum class Order { fifo, phase_ascending, phase_descending };
enum class Kind { ready, hit, projectile, death };
enum class Stop { event, drained, timeout, budget };
enum class Tie { serial, snapshot };
enum class Projectile { cancel_on_source_death, persist };
enum class Outcome { ongoing, team0_win, team1_win, draw, timeout, stalled, budget_exhausted };
// Values are stable domain IDs for the version-1 seed derivation.
enum class Stream { crit=0, target=1, shop=2, effects=3 };
struct Key { Time time; std::uint16_t phase; U64 sequence; };
struct Token { std::uint32_t slot; U64 generation; };
struct Event { Key key; Kind kind; std::uint32_t actor,target; std::optional<Token> token; };
struct Step { Stop stop; std::optional<Event> event; };
struct Lethal { std::uint32_t source,target; Kind kind; };

inline Time checked_add(Time time, Time delay) {
    if(time<0 || delay<0 || time>std::numeric_limits<Time>::max()-delay)
        throw std::invalid_argument("invalid time or delay");
    return time+delay;
}
inline std::string_view kind_name(Kind k) {
    switch(k) {
        case Kind::ready: return "ready";
        case Kind::hit: return "hit";
        case Kind::projectile: return "projectile";
        case Kind::death: return "death";
    }
    throw std::invalid_argument("invalid event kind");
}

// SplitMix64, modulo-2^64 operations on unsigned integers only.
inline constexpr U64 gamma=0x9e3779b97f4a7c15ULL;
inline constexpr U64 mix(U64 z) noexcept {
    z=(z^(z>>30))*0xbf58476d1ce4e5b9ULL;
    z=(z^(z>>27))*0x94d049bb133111ebULL;
    return z^(z>>31);
}
class Rng {
    U64 state_;
public:
    explicit Rng(U64 seed):state_(seed) {}
    U64 next() noexcept { state_+=gamma; return mix(state_); }
    U64 bounded(U64 n) {
        if(n==0) throw std::invalid_argument("zero RNG bound");
        const U64 threshold=(U64{0}-n)%n;
        U64 value;
        do { value=next(); } while(value<threshold);
        return value%n;
    }
};
class RngBank {
    std::array<Rng,4> streams_;
public:
    explicit RngBank(U64 root):streams_{Rng(mix(root^gamma)),Rng(mix(root^(gamma*2))),Rng(mix(root^(gamma*3))),Rng(mix(root^(gamma*4)))} {}
    U64 next(Stream stream) { return select(stream).next(); }
    U64 bounded(Stream stream,U64 n) { return select(stream).bounded(n); }
private:
    Rng& select(Stream stream) {
        const auto i=static_cast<unsigned>(stream);
        if(i>=streams_.size()) throw std::invalid_argument("invalid RNG stream");
        return streams_[i];
    }
};

inline std::uint16_t phase_rank(Order o,std::uint16_t phase) {
    switch(o) {
        case Order::fifo: return 0;
        case Order::phase_ascending: return phase;
        case Order::phase_descending: return static_cast<std::uint16_t>(65535U-phase);
    }
    throw std::invalid_argument("invalid order");
}
struct Later {
    Order order;
    bool operator()(const Event& a,const Event& b) const {
        if(a.key.time!=b.key.time) return a.key.time>b.key.time;
        const auto ap=phase_rank(order,a.key.phase),bp=phase_rank(order,b.key.phase);
        if(ap!=bp) return ap>bp;
        return a.key.sequence>b.key.sequence;
    }
};
class Queue {
    const Order order_;
    const U64 budget_;
    std::priority_queue<Event,std::vector<Event>,Later> events_;
    std::map<std::uint32_t,U64> generations_;
    Time now_=0;
    std::uint16_t current_rank_=0;
    U64 sequence_=0,popped_=0,stale_=0;
public:
    Queue(Order order,U64 budget):order_(order),budget_(budget),events_(Later{order}) {
        if(budget==0) throw std::invalid_argument("zero event budget");
        (void)phase_rank(order,0);
    }
    Time now() const noexcept { return now_; }
    U64 popped() const noexcept { return popped_; }
    U64 stale() const noexcept { return stale_; }
    Token token(std::uint32_t slot) const {
        const auto it=generations_.find(slot);
        return {slot,it==generations_.end()?U64{0}:it->second};
    }
    void cancel(std::uint32_t slot) {
        auto& g=generations_[slot];
        if(g==std::numeric_limits<U64>::max()) throw std::overflow_error("generation exhausted");
        ++g;
    }
    void schedule(Time time,std::uint16_t phase,Kind kind,std::uint32_t actor,std::uint32_t target,std::optional<Token> t={}) {
        (void)kind_name(kind);
        if(time<now_ || (time==now_ && phase_rank(order_,phase)<current_rank_))
            throw std::invalid_argument("cannot schedule into processed time/phase");
        if(t && t->generation!=token(t->slot).generation) throw std::invalid_argument("stale generation");
        if(sequence_==std::numeric_limits<U64>::max()) throw std::overflow_error("sequence exhausted");
        events_.push({{time,phase,sequence_},kind,actor,target,t});
        ++sequence_;
    }
    Step next(Time deadline) {
        if(deadline<now_) throw std::invalid_argument("deadline before current time");
        while(!events_.empty()) {
            if(events_.top().key.time>deadline) {
                if(deadline>now_) { now_=deadline; current_rank_=0; }
                return {Stop::timeout,{}};
            }
            if(popped_==budget_) return {Stop::budget,{}};
            auto event=events_.top(); events_.pop(); ++popped_;
            now_=event.key.time; current_rank_=phase_rank(order_,event.key.phase);
            if(event.token && event.token->generation!=token(event.token->slot).generation) { ++stale_; continue; }
            return {Stop::event,event};
        }
        return {Stop::drained,{}};
    }
};

// Caller supplies only already-classified lethal impacts in one time group.
// No damage arithmetic or event timing inferred here.
inline void apply_lethal_group(std::vector<bool>& alive,std::span<const Lethal> hits,Tie tie,Projectile projectile) {
    if((tie!=Tie::serial && tie!=Tie::snapshot) || (projectile!=Projectile::persist && projectile!=Projectile::cancel_on_source_death))
        throw std::invalid_argument("invalid lethal policy");
    for(const auto& hit:hits) {
        if(hit.source>=alive.size() || hit.target>=alive.size() || (hit.kind!=Kind::hit && hit.kind!=Kind::projectile))
            throw std::invalid_argument("invalid lethal impact");
    }
    const auto snapshot=tie==Tie::snapshot?alive:std::vector<bool>{};
    const auto& observed=tie==Tie::snapshot?snapshot:alive;
    for(const auto& hit:hits) {
        const bool source_ok=observed[hit.source] || (hit.kind==Kind::projectile && projectile==Projectile::persist);
        if(source_ok && observed[hit.target]) alive[hit.target]=false;
    }
}
inline Outcome outcome(bool team0_alive,bool team1_alive,Stop stop) {
    if(stop!=Stop::event && stop!=Stop::drained && stop!=Stop::timeout && stop!=Stop::budget)
        throw std::invalid_argument("invalid stop status");
    if(!team0_alive && !team1_alive) return Outcome::draw;
    if(!team1_alive) return Outcome::team0_win;
    if(!team0_alive) return Outcome::team1_win;
    switch(stop) {
        case Stop::event: return Outcome::ongoing;
        case Stop::drained: return Outcome::stalled;
        case Stop::timeout: return Outcome::timeout;
        case Stop::budget: return Outcome::budget_exhausted;
    }
    throw std::invalid_argument("invalid stop status");
}
// ASCII TSV v1, locale-independent, LF terminated; no struct dumps/padding.
inline std::string serialize(const Event& e) {
    if(e.key.time<0) throw std::invalid_argument("invalid event time");
    std::string out;
    auto number=[&out](auto value) {
        char buf[32];
        auto result=std::to_chars(buf,buf+sizeof(buf),value);
        if(result.ec!=std::errc{}) throw std::runtime_error("serialization failed");
        out.append(buf,result.ptr);
        out.push_back('\t');
    };
    number(e.key.time); number(e.key.phase); number(e.key.sequence);
    out+=kind_name(e.kind); out.push_back('\t'); number(e.actor); number(e.target);
    if(e.token) { number(e.token->slot); number(e.token->generation); out.back()='\n'; }
    else out+="-\t-\n";
    return out;
}
}
