#include "lobby.hpp"
#include <iostream>
#include <set>
#include <string_view>
using namespace a18;
#define CHECK(x) do { if (!(x)) throw std::runtime_error("check failed: " #x); } while (false)
template<class F> void rejects(Lobby& l, F f) {
    auto before = l.state();
    bool rejected = false;
    try { f(); } catch (const std::invalid_argument&) { rejected = true; }
    CHECK(rejected); CHECK(l.state() == before);
}
Config config(int n = 8) { Config c; c.rounds.resize(n); return c; }
void next(Lobby& l) { l.tick(l.state().remaining); }
void combat(Lobby& l) {
    while (l.state().phase == Phase::Carousel || l.state().phase == Phase::Augment ||
           l.state().phase == Phase::Planning) next(l);
    CHECK(l.state().phase == Phase::Combat);
}
std::vector<CombatResult> results(const Lobby& l, Outcome o = Outcome::Draw) {
    std::vector<CombatResult> r;
    for (auto m : l.state().matches) if (m.kind != MatchKind::Bye)
        r.push_back({m, o, o == Outcome::AWin || o == Outcome::BWin ? std::optional<int>(1) : std::nullopt,
                     o == Outcome::Timeout ? l.state().remaining : 1});
    return r;
}
void settle(Lobby& l, const std::vector<CombatResult>& r) {
    l.submit(r); next(l); CHECK(l.state().phase == Phase::Resolution);
}
void eliminate_one(Lobby& l) {
    combat(l); auto r = results(l); r[0].outcome = Outcome::AWin; r[0].survivors = 1;
    settle(l, r); next(l);
}
void eight_players_start() {
    Lobby l(config(), 1);
    CHECK(l.state().round == 1); CHECK(l.state().phase == Phase::Planning);
    CHECK(l.state().remaining == 10); CHECK(l.state().now == 0); CHECK(l.state().matches.empty());
    for (int i = 0; i < 8; ++i) {
        const auto& p = l.state().players[i]; CHECK(p.id == i); CHECK(p.hp == 10); CHECK(!p.rank);
        CHECK(p.pvp == Stats{} && p.ghost == Stats{} && p.pve == Stats{});
    }
    combat(l); CHECK(l.state().matches.size() == 4);
    std::set<int> ids;
    for (auto m : l.state().matches) { CHECK(m.kind == MatchKind::PvP && m.b); ids.insert(m.a); ids.insert(*m.b); }
    CHECK(ids.size() == 8);
}
void invalid_phase_action() {
    Lobby l(config(), 1);
    rejects(l,[&]{l.act(-1,Action::Ready);}); rejects(l,[&]{l.act(8,Action::Ready);});
    rejects(l,[&]{l.act(0,Action::AugmentChoice);}); rejects(l,[&]{l.tick(-1);});
    rejects(l,[&]{l.tick(11);}); rejects(l,[&]{l.submit({});});
    l.act(0,Action::Ready); CHECK(l.observe(0).own_acknowledged);
    rejects(l,[&]{l.act(0,Action::Ready);}); l.tick(3); CHECK(l.state().remaining == 7 && l.state().now == 3);
    next(l); CHECK(!l.observe(0).own_acknowledged);
    rejects(l,[&]{l.act(0,Action::Ready);});
}
void odd_survivor_ghost() {
    Lobby l(config(), 1); eliminate_one(l); combat(l);
    auto r = results(l); int ghost = 0, real = 0, a = -1, b = -1;
    std::set<int> participants;
    for (auto& x : r) {
        CHECK(participants.insert(x.match.a).second);
        if (x.match.kind == MatchKind::Ghost) {
            ++ghost; CHECK(x.match.b); a=x.match.a; b=*x.match.b; CHECK(a!=b);
            CHECK(l.state().players[b].hp > 0); x.outcome=Outcome::BWin; x.survivors=1;
        } else { ++real; CHECK(x.match.kind == MatchKind::PvP && x.match.b); CHECK(participants.insert(*x.match.b).second); }
    }
    CHECK(ghost==1 && real==3 && participants.size()==7 && participants.contains(b));
    auto donor=l.state().players[b]; settle(l,r);
    CHECK(l.state().players[a].hp==0 && l.state().players[a].ghost.losses==1);
    CHECK(l.state().players[b].hp==donor.hp && l.state().players[b].ghost==donor.ghost);
    CHECK(l.state().players[b].pvp.draws==donor.pvp.draws+1);
}
void elimination_rank() {
    Lobby l(config(), 1); combat(l); auto r=results(l); int loser=*r[0].match.b, winner=r[0].match.a;
    r[0].outcome=Outcome::AWin; r[0].survivors=1; settle(l,r);
    CHECK(l.state().players[loser].hp==0 && l.state().players[loser].rank==8);
    CHECK(l.state().players[winner].hp==10 && !l.state().players[winner].rank);
    CHECK(l.state().players[winner].pvp.wins==1 && l.state().players[loser].pvp.losses==1);
    next(l); rejects(l,[&]{l.act(loser,Action::Ready);});
}
void simultaneous_elimination_tie_rule() {
    auto c=config(); c.rounds[0].per_survivor=1; Lobby l(c,1); combat(l); auto r=results(l);
    int better=*r[0].match.b, worse=*r[1].match.b;
    r[0].outcome=r[1].outcome=Outcome::AWin; r[0].survivors=1; r[1].survivors=3;
    settle(l,r); CHECK(l.state().players[better].rank==7 && l.state().players[worse].rank==8);
    // Equal raw and prior HP: stable ID decides, not submission order.
    Lobby t(c,1); combat(t); r=results(t); int a=*r[0].match.b,b=*r[1].match.b;
    r[0].outcome=r[1].outcome=Outcome::AWin; r[0].survivors=r[1].survivors=1;
    std::reverse(r.begin(),r.end()); settle(t,r);
    CHECK(t.state().players[std::min(a,b)].rank==7 && t.state().players[std::max(a,b)].rank==8);
    // Second-round players with unequal prior HP and opposite raw-HP ordering.
    for (auto rule : {TieRule::PostHpFirst,TieRule::PreHpFirst}) {
        auto d=config(); d.tie=rule; d.initial_hp=20; d.rounds[0].base_loss=5;
        d.rounds[1].base_loss=20; d.rounds[1].per_survivor=1;
        Lobby u(d,1); combat(u); auto first=results(u); int low=*first[0].match.b;
        first[0].outcome=Outcome::AWin; first[0].survivors=1; settle(u,first); next(u); combat(u);
        auto second=results(u); int high=-1;
        for(auto& x:second) if(x.match.a==low || *x.match.b==low) {
            x.outcome=x.match.a==low?Outcome::BWin:Outcome::AWin; x.survivors=1;
        } else if(high==-1) { high=*x.match.b; x.outcome=Outcome::AWin; x.survivors=10; }
        CHECK(high>=0); settle(u,second);
        CHECK(u.state().players[low].rank==(rule==TieRule::PostHpFirst?7:8));
        CHECK(u.state().players[high].rank==(rule==TieRule::PostHpFirst?8:7));
    }
}
void timeout_not_win() {
    auto c=config(2); Lobby l(c,1); combat(l); auto r=results(l,Outcome::Timeout);
    auto bad=r; bad[0].survivors=1; rejects(l,[&]{l.submit(bad);}); settle(l,r);
    for(auto p:l.state().players) CHECK(p.hp==10 && p.pvp.timeouts==1 && p.pvp.wins==0 && p.pvp.losses==0);
    next(l); combat(l); next(l); // no submitted batch -> explicit deadline timeout
    for(auto p:l.state().players) CHECK(p.hp==10 && p.pvp.timeouts==2 && p.pvp.wins==0 && !p.rank);
    next(l); CHECK(l.state().phase==Phase::Exhausted && !l.state().champion);
}
void end_all_ranked() {
    Lobby l(config(),1);
    for(int expected : {4,2,1}) {
        combat(l); settle(l,results(l,Outcome::AWin)); int n=0; for(auto p:l.state().players) n+=p.hp>0;
        CHECK(n==expected); next(l);
    }
    CHECK(l.state().phase==Phase::Finished && l.state().champion);
    std::set<int> ranks;
    for(auto p:l.state().players) { CHECK(p.rank); ranks.insert(*p.rank); CHECK((p.hp>0)==(*p.rank==1)); }
    CHECK(ranks==std::set<int>({1,2,3,4,5,6,7,8}));
    rejects(l,[&]{l.tick(1);}); rejects(l,[&]{l.act(*l.state().champion,Action::Ready);});
}
void hooks_clock() {
    auto c=config(); c.rounds[0].kind=RoundKind::PvE; c.rounds[0].carousel=2; c.rounds[0].augment=3;
    Lobby l(c,1); CHECK(l.state().phase==Phase::Carousel && l.state().remaining==2);
    l.act(0,Action::CarouselChoice); next(l); CHECK(l.state().phase==Phase::Augment && l.state().remaining==3);
    l.act(0,Action::AugmentChoice); next(l); CHECK(l.state().phase==Phase::Planning && l.state().now==5);
    combat(l); CHECK(l.state().matches.size()==8 && l.state().now==15);
    for(auto m:l.state().matches) CHECK(m.kind==MatchKind::PvE && !m.b);
    settle(l,results(l,Outcome::AWin)); CHECK(l.state().now==35);
    for(auto p:l.state().players) CHECK(p.hp==10 && p.pve.wins==1 && p.pvp==Stats{});
    next(l); CHECK(l.state().round==2 && l.state().now==40);
}
void matching_fairness() {
    auto c=config(); c.recent_window=2; Lobby l(c,1); std::set<std::pair<int,int>> seen;
    for(int i=0;i<3;++i) {
        combat(l); for(auto m:l.state().matches) {
            auto p=std::minmax(m.a,*m.b); CHECK(seen.emplace(p.first,p.second).second);
            CHECK(l.state().history.meetings[m.a][*m.b]==1);
            CHECK(l.state().history.meetings[*m.b][m.a]==1);
        }
        settle(l,results(l)); next(l);
    }
    CHECK(seen.size()==12);
}
void deterministic_noninterference() {
    Lobby a(config(),1), b(config(),1), c(config(),2);
    for(int i=0;i<8;++i) CHECK(a.observe(i)==b.observe(i) && a.observe(i)==c.observe(i));
    combat(a); combat(b); combat(c); CHECK(a.state()==b.state());
    for(int i=0;i<8;++i) CHECK(a.observe(i)==c.observe(i));
    auto r=results(a); a.submit(r); CHECK(a.observe(0)==b.observe(0)); // pending result invisible
    b.submit(results(b)); c.submit(results(c)); next(a); next(b); next(c);
    CHECK(a.state()==b.state()); next(a); next(c);
    for(int i=0;i<8;++i) CHECK(a.observe(i)==c.observe(i));
}
void batch_atomicity() {
    Lobby l(config(),1), other(config(),1); combat(l); combat(other); auto r=results(l,Outcome::AWin);
    auto bad=r; bad.pop_back(); rejects(l,[&]{l.submit(bad);});
    bad=r; bad[1]=bad[0]; rejects(l,[&]{l.submit(bad);});
    bad=r; ++bad[0].match.round; rejects(l,[&]{l.submit(bad);});
    bad=r; bad[0].match.kind=MatchKind::Ghost; rejects(l,[&]{l.submit(bad);});
    bad=r; bad[0].match.a=8; rejects(l,[&]{l.submit(bad);});
    bad=r; bad[0].outcome=Outcome::Unknown; rejects(l,[&]{l.submit(bad);});
    bad=r; bad[0].outcome=static_cast<Outcome>(999); rejects(l,[&]{l.submit(bad);});
    bad=r; bad[0].survivors.reset(); rejects(l,[&]{l.submit(bad);});
    bad=r; bad[0].survivors=-1; rejects(l,[&]{l.submit(bad);});
    bad=r; bad[0].survivors=57; rejects(l,[&]{l.submit(bad);});
    bad=r; bad[0].elapsed=21; rejects(l,[&]{l.submit(bad);});
    bad=r; bad[0].elapsed=-1; rejects(l,[&]{l.submit(bad);});
    bad=r; bad[0].outcome=Outcome::Timeout; bad[0].survivors.reset(); rejects(l,[&]{l.submit(bad);});
    auto before=l.state().players; l.submit(r); CHECK(l.state().players==before);
    rejects(l,[&]{l.submit(r);}); rejects(l,[&]{l.tick(21);});
    std::reverse(r.begin(),r.end()); other.submit(r); CHECK(l.state()==other.state());
    next(l); next(other); CHECK(l.state()==other.state());
}
void bye_and_exhaustion() {
    auto c=config(2); c.odd=OddPolicy::Bye; Lobby l(c,1); eliminate_one(l); combat(l);
    int bye=-1; for(auto m:l.state().matches) if(m.kind==MatchKind::Bye){CHECK(bye==-1 && !m.b);bye=m.a;}
    CHECK(bye>=0 && l.state().matches.size()==4); auto prior=l.state().players[bye];
    auto r=results(l); CHECK(r.size()==3); settle(l,r); CHECK(l.state().players[bye]==prior);
    next(l); CHECK(l.state().phase==Phase::Exhausted && !l.state().champion);
    int ranked=0; for(auto p:l.state().players) ranked+=p.rank.has_value(); CHECK(ranked==1);
}
void invalid_config() {
    auto invalid=[](Config c){ bool rejected=false; try {Lobby l(c,1); (void)l;} catch(const std::invalid_argument&){rejected=true;} CHECK(rejected); };
    invalid(Config{}); auto c=config(); c.initial_hp=0; invalid(c); c=config(); c.initial_hp=std::numeric_limits<Hp>::max(); invalid(c);
    c=config(); c.rounds[0].planning=0; invalid(c); c=config(); c.rounds[0].base_loss=-1; invalid(c);
    c=config(); c.rounds[0].per_survivor=std::numeric_limits<Hp>::max(); invalid(c);
    c=config(); c.odd=static_cast<OddPolicy>(99); invalid(c); c=config(); c.patch=""; invalid(c);
    c=config(); c.rounds[0].kind=static_cast<RoundKind>(99); invalid(c); c=config(); c.max_survivors=0; invalid(c);
    c=config(); c.recent_window=-1; invalid(c);
}
void all_eliminated() {
    auto c=config(); c.rounds[0].draw_loss=10; Lobby l(c,1); combat(l); settle(l,results(l)); next(l);
    CHECK(l.state().phase==Phase::Finished && !l.state().champion);
    for(int i=0;i<8;++i) CHECK(l.state().players[i].hp==0 && l.state().players[i].rank==i+1);
}
void ghost_rotation() {
    Lobby l(config(8),1); eliminate_one(l); std::set<int> extras;
    for(int i=0;i<7;++i) { combat(l); auto r=results(l); for(auto& x:r) if(x.match.kind==MatchKind::Ghost) {
        CHECK(extras.insert(x.match.a).second); x.outcome=Outcome::AWin; x.survivors=1;
    } settle(l,r); next(l); }
    CHECK(extras.size()==7);
    for(int id:extras) CHECK(l.state().players[id].ghost.wins==1 && l.state().players[id].pvp.wins<=1);
}
int main(int argc,char** argv) {
    const std::pair<std::string_view,void(*)()> cases[]={
        {"eight_players_start",eight_players_start},{"invalid_phase_action",invalid_phase_action},
        {"odd_survivor_ghost",odd_survivor_ghost},{"elimination_rank",elimination_rank},
        {"simultaneous_elimination_tie_rule",simultaneous_elimination_tie_rule},{"timeout_not_win",timeout_not_win},
        {"end_all_ranked",end_all_ranked},{"hooks_clock",hooks_clock},{"matching_fairness",matching_fairness},
        {"deterministic_noninterference",deterministic_noninterference},{"batch_atomicity",batch_atomicity},
        {"bye_and_exhaustion",bye_and_exhaustion},{"invalid_config",invalid_config},{"all_eliminated",all_eliminated},
        {"ghost_rotation",ghost_rotation}};
    if(argc!=2) return 2;
    for(auto [name,fn]:cases) if(name==argv[1]) { try {fn(); return 0;} catch(const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;} }
    return 2;
}
