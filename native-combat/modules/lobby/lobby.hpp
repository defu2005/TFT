#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <limits>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace a18 {
using Ms = std::int64_t;
using Hp = std::int64_t;
constexpr int player_count = 8;
enum class Phase { Carousel, Augment, Planning, Combat, Resolution, Finished, Exhausted };
enum class RoundKind { PvP, PvE };
enum class MatchKind { PvP, Ghost, PvE, Bye };
enum class Outcome { AWin, BWin, Draw, Timeout, Unknown };
enum class OddPolicy { Ghost, Bye };
enum class TieRule { PostHpFirst, PreHpFirst };
enum class Action { CarouselChoice, AugmentChoice, Ready };
struct RoundRule {
    RoundKind kind = RoundKind::PvP;
    Ms carousel = 0, augment = 0, planning = 10, combat = 20, resolution = 5;
    Hp base_loss = 10, per_survivor = 0, draw_loss = 0, timeout_loss = 0;
};
struct Config {
    std::string patch = "synthetic-a18-v1";
    Hp initial_hp = 10;
    int max_survivors = 56, recent_window = 1;
    OddPolicy odd = OddPolicy::Ghost;
    TieRule tie = TieRule::PostHpFirst;
    std::vector<RoundRule> rounds;
};
struct Stats {
    int wins = 0, losses = 0, draws = 0, timeouts = 0;
    bool operator==(const Stats&) const = default;
};
struct Player {
    int id = 0;
    Hp hp = 0;
    std::optional<int> rank;
    Stats pvp, ghost, pve;
    bool operator==(const Player&) const = default;
};
struct Match {
    int round = 0, id = 0;
    MatchKind kind = MatchKind::PvP;
    int a = 0;
    std::optional<int> b;
    bool operator==(const Match&) const = default;
};
struct CombatResult {
    Match match;
    Outcome outcome = Outcome::Unknown;
    std::optional<int> survivors;
    Ms elapsed = 0;
    bool operator==(const CombatResult&) const = default;
};
using Matrix = std::array<std::array<int, player_count>, player_count>;
struct History {
    Matrix meetings{}, last_met{}, ghost_meetings{};
    std::array<int, player_count> extras{}, donors{};
    bool operator==(const History&) const = default;
};
struct State {
    std::array<Player, player_count> players{};
    int round = 1;
    Phase phase = Phase::Planning;
    Ms remaining = 0, now = 0;
    std::array<bool, player_count> acknowledged{};
    History history;
    std::vector<Match> matches;
    std::optional<std::vector<CombatResult>> pending;
    std::optional<int> champion;
    bool operator==(const State&) const = default;
};
struct PublicPlayer {
    int id;
    Hp hp;
    std::optional<int> rank;
    bool operator==(const PublicPlayer&) const = default;
};
struct Observation {
    int self, round;
    Phase phase;
    Ms remaining;
    std::array<PublicPlayer, player_count> players;
    bool own_acknowledged;
    bool operator==(const Observation&) const = default;
};
// Trusted simulator only. Policy callers must receive observe(), never state().
class Lobby {
public:
    explicit Lobby(Config cfg, std::uint64_t seed) : cfg_(std::move(cfg)), seed_(seed) {
        validate_config();
        for (int i=0;i<player_count;++i) {
            s_.players[i].id=i;
            s_.players[i].hp=cfg_.initial_hp;
        }
        start_round(s_);
    }
    const State& state() const noexcept { return s_; }
    Observation observe(int id) const {
        if(!valid_id(id)) throw std::invalid_argument("invalid observer");
        Observation out{id,s_.round,s_.phase,s_.remaining,{},s_.acknowledged.at(id)};
        for (const auto& p:s_.players) out.players[p.id]={p.id,p.hp,p.rank};
        return out;
    }
    void act(int id, Action a) {
        if(!valid_id(id)) throw std::invalid_argument("invalid player");
        const auto& p=s_.players.at(id);
        require(p.hp>0 && !p.rank,"inactive player");
        require((s_.phase==Phase::Carousel && a==Action::CarouselChoice) ||
                (s_.phase==Phase::Augment && a==Action::AugmentChoice) ||
                (s_.phase==Phase::Planning && a==Action::Ready),"action not legal in phase");
        require(!s_.acknowledged.at(id),"duplicate action");
        s_.acknowledged.at(id)=true;
    }
    // No skipping phase boundaries. Results are staged, then committed at combat deadline.
    void tick(Ms delta) {
        require(delta>0 && delta<=s_.remaining,"invalid clock advance");
        State next=s_;
        next.remaining-=delta;
        next.now+=delta;
        if (next.remaining==0) transition(next);
        s_=std::move(next);
    }
    void submit(const std::vector<CombatResult>& batch) {
        require(s_.phase==Phase::Combat && !s_.pending,"not accepting combat batch");
        std::size_t expected=0;
        for (const auto& m:s_.matches) expected+=m.kind!=MatchKind::Bye;
        require(batch.size()==expected,"incomplete or extra combat results");
        std::array<std::optional<CombatResult>,player_count> slots{};
        for (const auto& x:batch) {
            int id=x.match.id;
            require(id>=0 && static_cast<std::size_t>(id)<s_.matches.size(),"invalid match ID");
            require(x.match==s_.matches[id] && x.match.kind!=MatchKind::Bye,"match identity mismatch");
            require(!slots[id],"duplicate result");
            validate_result(x,rule(s_));
            slots[id]=x;
        }
        std::vector<CombatResult> canonical;
        canonical.reserve(expected);
        for (const auto& m:s_.matches) if (m.kind!=MatchKind::Bye) {
            require(slots[m.id].has_value(),"missing combat result");
            canonical.push_back(*slots[m.id]);
        }
        s_.pending.emplace(std::move(canonical));
    }
private:
    static constexpr Hp hp_bound=1000000000;
    static constexpr Ms clock_bound=600000;
    static constexpr int rounds_bound=10000;
    Config cfg_;
    std::uint64_t seed_;
    State s_;
    static void require(bool ok,const char* msg) { if(!ok) throw std::invalid_argument(msg); }
    static bool valid_id(int id) { return id>=0 && id<player_count; }
    static bool valid_hp(Hp v) { return v>=0 && v<=hp_bound; }
    void validate_config() const {
        require(!cfg_.patch.empty() && cfg_.patch.size()<=128,"invalid patch label");
        require(cfg_.initial_hp>0 && valid_hp(cfg_.initial_hp),"invalid initial HP");
        require(cfg_.max_survivors>0 && cfg_.max_survivors<=1000000,"invalid survivor bound");
        require(cfg_.recent_window>=0 && cfg_.recent_window<=rounds_bound,"invalid recent window");
        require(cfg_.odd==OddPolicy::Ghost || cfg_.odd==OddPolicy::Bye,"invalid odd policy");
        require(cfg_.tie==TieRule::PostHpFirst || cfg_.tie==TieRule::PreHpFirst,"invalid tie rule");
        require(!cfg_.rounds.empty() && cfg_.rounds.size()<=rounds_bound,"invalid schedule");
        for(const auto& r:cfg_.rounds) {
            require(r.kind==RoundKind::PvP || r.kind==RoundKind::PvE,"invalid round kind");
            for(auto v:{r.carousel,r.augment}) require(v>=0 && v<=clock_bound,"invalid optional clock");
            for(auto v:{r.planning,r.combat,r.resolution}) require(v>0 && v<=clock_bound,"invalid required clock");
            for(auto v:{r.base_loss,r.per_survivor,r.draw_loss,r.timeout_loss}) require(valid_hp(v),"invalid HP rule");
        }
        // Max raw loss <= 1e9 + 1e9*1e6, total clock <= 1e4*5*6e5: both fit i64.
    }
    const RoundRule& rule(const State& s) const { return cfg_.rounds[s.round-1]; }
    static void enter(State& s,Phase p,Ms duration) {
        s.phase=p; s.remaining=duration; s.acknowledged.fill(false);
    }
    void start_round(State& s) const {
        s.matches.clear(); s.pending.reset();
        const auto& r=rule(s);
        if(r.carousel>0) enter(s,Phase::Carousel,r.carousel);
        else if(r.augment>0) enter(s,Phase::Augment,r.augment);
        else enter(s,Phase::Planning,r.planning);
    }
    static std::uint64_t mix(std::uint64_t x) {
        x=(x^(x>>30))*0xbf58476d1ce4e5b9ULL;
        x=(x^(x>>27))*0x94d049bb133111ebULL;
        return x^(x>>31);
    }
    static std::uint64_t bounded(std::uint64_t& rng,std::uint64_t n) {
        const auto threshold=(std::uint64_t(0)-n)%n;
        std::uint64_t r;
        do { rng+=0x9e3779b97f4a7c15ULL; r=mix(rng); } while(r<threshold);
        return r%n;
    }
    using Pair=std::pair<int,int>;
    using Score=std::pair<int,int>;
    Score pair_cost(const State& s,int a,int b) const {
        int last=s.history.last_met[a][b];
        return {last>0 && s.round-last<=cfg_.recent_window ? 1:0,s.history.meetings[a][b]};
    }
    void search_pairs(const State& s,const std::vector<int>& ids,std::vector<Pair>& current,
                      Score score,std::optional<Score>& best_score,std::vector<Pair>& best) const {
        if(ids.empty()) {
            if(!best_score || score<*best_score) { best_score=score; best=current; }
            return;
        }
        int a=ids.front();
        for(std::size_t i=1;i<ids.size();++i) {
            int b=ids[i]; auto cost=pair_cost(s,a,b);
            auto rest=ids; rest.erase(rest.begin()+i); rest.erase(rest.begin());
            current.emplace_back(a,b);
            search_pairs(s,rest,current,{score.first+cost.first,score.second+cost.second},best_score,best);
            current.pop_back();
        }
    }
    static void add_match(State& s,MatchKind kind,int a,std::optional<int> b={}) {
        s.matches.push_back({s.round,static_cast<int>(s.matches.size()),kind,a,b});
    }
    void schedule(State& s) const {
        std::vector<int> ids;
        for(const auto& p:s.players) if(p.hp>0 && !p.rank) ids.push_back(p.id);
        if(ids.size()<2) throw std::logic_error("cannot schedule terminal lobby");
        if(rule(s).kind==RoundKind::PvE) {
            for(int id:ids) add_match(s,MatchKind::PvE,id);
            return;
        }
        // Deterministic round-local seed stream, independent of input action order.
        std::uint64_t rng=mix(seed_^mix(static_cast<std::uint64_t>(s.round)));
        for(std::size_t i=ids.size();i>1;--i) std::swap(ids[i-1],ids[bounded(rng,i)]);
        std::optional<int> extra;
        if(ids.size()%2) {
            auto it=std::min_element(ids.begin(),ids.end(),[&](int a,int b){return s.history.extras[a]<s.history.extras[b];});
            extra=*it; ids.erase(it); ++s.history.extras[*extra];
        }
        std::vector<Pair> current,best; std::optional<Score> best_score;
        search_pairs(s,ids,current,{0,0},best_score,best);
        for(auto [a,b]:best) {
            add_match(s,MatchKind::PvP,a,b);
            ++s.history.meetings[a][b]; ++s.history.meetings[b][a];
            s.history.last_met[a][b]=s.history.last_met[b][a]=s.round;
        }
        if(extra) {
            if(cfg_.odd==OddPolicy::Bye) add_match(s,MatchKind::Bye,*extra);
            else {
                auto donor_cost=[&](int id){return Score{s.history.ghost_meetings[*extra][id],s.history.donors[id]};};
                int donor=*std::min_element(ids.begin(),ids.end(),[&](int a,int b){return donor_cost(a)<donor_cost(b);});
                add_match(s,MatchKind::Ghost,*extra,donor);
                ++s.history.ghost_meetings[*extra][donor]; ++s.history.donors[donor];
            }
        }
    }
    void validate_result(const CombatResult& x,const RoundRule& r) const {
        require(x.elapsed>=0 && x.elapsed<=r.combat,"invalid combat elapsed");
        switch(x.outcome) {
            case Outcome::AWin: case Outcome::BWin:
                require(x.survivors && *x.survivors>0 && *x.survivors<=cfg_.max_survivors,"unknown or invalid winner survivors"); break;
            case Outcome::Timeout:
                require(x.elapsed==r.combat && !x.survivors,"invalid timeout"); break;
            case Outcome::Draw:
                require(!x.survivors,"draw cannot have winner survivors"); break;
            default: throw std::invalid_argument("unknown combat outcome");
        }
    }
    static void apply_side(Player& p,Hp& raw,MatchKind kind,bool side_a,
                           const CombatResult& x,const RoundRule& r) {
        Stats& st=kind==MatchKind::PvP?p.pvp:kind==MatchKind::Ghost?p.ghost:p.pve;
        switch(x.outcome) {
            case Outcome::Draw: ++st.draws; raw-=r.draw_loss; break;
            case Outcome::Timeout: ++st.timeouts; raw-=r.timeout_loss; break;
            case Outcome::AWin: case Outcome::BWin:
                if((x.outcome==Outcome::AWin)==side_a) ++st.wins;
                else { ++st.losses; raw-=r.base_loss+r.per_survivor*static_cast<Hp>(*x.survivors); }
                break;
            default: throw std::logic_error("unvalidated result");
        }
    }
    void resolve(State& s) const {
        const auto& r=rule(s);
        std::array<Hp,player_count> before{},raw{};
        int alive_before=0;
        for(const auto& p:s.players) { before[p.id]=raw[p.id]=p.hp; alive_before+=p.hp>0; }
        auto batch=s.pending.value_or(std::vector<CombatResult>{});
        if(!s.pending) for(const auto& m:s.matches) if(m.kind!=MatchKind::Bye)
            batch.push_back({m,Outcome::Timeout,std::nullopt,r.combat});
        for(const auto& x:batch) {
            const auto& m=x.match;
            apply_side(s.players[m.a],raw[m.a],m.kind,true,x,r);
            if(m.kind==MatchKind::PvP) apply_side(s.players[*m.b],raw[*m.b],m.kind,false,x,r);
        }
        std::vector<int> eliminated; int alive_after=0; int survivor=-1;
        for(auto& p:s.players) {
            p.hp=std::max<Hp>(0,raw[p.id]);
            if(before[p.id]>0 && p.hp==0) eliminated.push_back(p.id);
            if(p.hp>0) { ++alive_after; survivor=p.id; }
        }
        auto rank_key=[&](int id) { return cfg_.tie==TieRule::PostHpFirst?std::pair{raw[id],before[id]}:std::pair{before[id],raw[id]}; };
        std::sort(eliminated.begin(),eliminated.end(),[&](int a,int b){
            auto ka=rank_key(a),kb=rank_key(b); return ka==kb?a<b:ka>kb;
        });
        int rank=alive_before-static_cast<int>(eliminated.size())+1;
        for(int id:eliminated) s.players[id].rank=rank++;
        if(alive_after==1) { s.players[survivor].rank=1; s.champion=survivor; }
        s.pending.reset();
    }
    void transition(State& s) const {
        const auto& r=rule(s);
        switch(s.phase) {
            case Phase::Carousel:
                if(r.augment>0) enter(s,Phase::Augment,r.augment);
                else enter(s,Phase::Planning,r.planning);
                break;
            case Phase::Augment: enter(s,Phase::Planning,r.planning); break;
            case Phase::Planning: schedule(s); enter(s,Phase::Combat,r.combat); break;
            case Phase::Combat: resolve(s); enter(s,Phase::Resolution,r.resolution); break;
            case Phase::Resolution:
                s.matches.clear();
                if(std::all_of(s.players.begin(),s.players.end(),[](const Player& p){return p.rank.has_value();})) enter(s,Phase::Finished,0);
                else if(static_cast<std::size_t>(s.round)==cfg_.rounds.size()) enter(s,Phase::Exhausted,0);
                else { ++s.round; start_round(s); }
                break;
            default: throw std::logic_error("terminal transition");
        }
    }
};
} // namespace a18
