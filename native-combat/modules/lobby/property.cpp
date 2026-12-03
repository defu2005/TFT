#include "lobby.hpp"
#include <iostream>
#include <set>
using namespace a18;
#define CHECK(x) do { if (!(x)) throw std::runtime_error("check failed: " #x); } while (false)
void step(Lobby& l) { l.tick(l.state().remaining); }
void to_combat(Lobby& l) {
    while(l.state().phase==Phase::Carousel || l.state().phase==Phase::Augment ||
          l.state().phase==Phase::Planning) step(l);
    CHECK(l.state().phase==Phase::Combat);
}
void verify_population(const State& s) {
    std::set<int> ranks;
    for(int i=0;i<8;++i) {
        auto p=s.players[i]; CHECK(p.id==i && p.hp>=0);
        if(p.hp==0) CHECK(p.rank);
        if(p.rank) { CHECK(*p.rank>=1 && *p.rank<=8); CHECK(ranks.insert(*p.rank).second); }
        if(p.hp>0 && p.rank) CHECK(*p.rank==1 && s.champion==i);
    }
    if(s.phase==Phase::Finished) CHECK(ranks.size()==8);
    if(s.phase==Phase::Exhausted) CHECK(ranks.size()<8 && !s.champion);
}
void property_lobbies() {
    // Fixed before running: all seeds 0..63, 12 synthetic rounds each, no selection.
    for(std::uint64_t seed=0;seed<64;++seed) {
        Config c; c.initial_hp=20; c.odd=seed%2?OddPolicy::Ghost:OddPolicy::Bye;
        c.tie=seed%3?TieRule::PostHpFirst:TieRule::PreHpFirst; c.rounds.resize(12);
        for(int i=0;i<12;++i) {
            auto& r=c.rounds[i]; r.kind=i%4==0?RoundKind::PvE:RoundKind::PvP;
            r.carousel=i%5==0?2:0; r.augment=i%3==0?3:0;
            r.base_loss=3+i%4; r.per_survivor=2; r.draw_loss=i%2; r.timeout_loss=i%3;
        }
        Lobby a(c,seed),b(c,seed);
        while(a.state().phase!=Phase::Finished && a.state().phase!=Phase::Exhausted) {
            CHECK(a.state()==b.state()); verify_population(a.state()); to_combat(a); to_combat(b);
            auto start=a.state(); CHECK(start==b.state()); const auto& r=c.rounds[start.round-1];
            std::array<int,8> visits{}; std::array<Hp,8> hp{}; std::array<Player,8> expected=start.players;
            for(auto p:start.players) hp[p.id]=p.hp;
            std::vector<CombatResult> batch;
            for(auto m:start.matches) {
                CHECK(start.players[m.a].hp>0 && m.round==start.round); ++visits[m.a];
                if(m.kind==MatchKind::PvP || m.kind==MatchKind::Ghost) {
                    CHECK(m.b && *m.b!=m.a && start.players[*m.b].hp>0);
                    if(m.kind==MatchKind::PvP) ++visits[*m.b];
                } else CHECK(!m.b);
                if(m.kind==MatchKind::Bye) continue;
                int outcome=static_cast<int>((seed+3*start.round+5*m.id)%4);
                int count=1+(start.round+m.id)%3;
                batch.push_back({m,static_cast<Outcome>(outcome),outcome<2?std::optional<int>(count):std::nullopt,
                                 outcome==3?r.combat:1});
                auto apply=[&](int id,bool side_a) {
                    auto& p=expected[id]; auto& st=m.kind==MatchKind::PvP?p.pvp:m.kind==MatchKind::Ghost?p.ghost:p.pve;
                    Hp loss=0;
                    if(outcome==2) { ++st.draws; loss=r.draw_loss; }
                    else if(outcome==3) { ++st.timeouts; loss=r.timeout_loss; }
                    else if((outcome==0)==side_a) ++st.wins;
                    else { ++st.losses; loss=r.base_loss+r.per_survivor*count; }
                    hp[id]=std::max<Hp>(0,hp[id]-loss);
                };
                apply(m.a,true); if(m.kind==MatchKind::PvP) apply(*m.b,false);
            }
            for(int i=0;i<8;++i) CHECK(visits[i]==(start.players[i].hp>0?1:0));
            a.submit(batch); std::reverse(batch.begin(),batch.end()); b.submit(batch);
            CHECK(a.state()==b.state()); CHECK(a.state().players==start.players);
            step(a); step(b); CHECK(a.state()==b.state()); verify_population(a.state());
            for(int i=0;i<8;++i) {
                auto p=a.state().players[i]; CHECK(p.hp==hp[i]);
                CHECK(p.pvp==expected[i].pvp && p.ghost==expected[i].ghost && p.pve==expected[i].pve);
                if(start.players[i].rank) CHECK(p.rank==start.players[i].rank);
            }
            step(a); step(b);
        }
        CHECK(a.state()==b.state()); verify_population(a.state());
    }
}
void noninterference() {
    Config c; c.rounds.resize(2); Lobby a(c,1),b(c,2);
    to_combat(a); to_combat(b); CHECK(a.state().matches!=b.state().matches);
    for(int i=0;i<8;++i) CHECK(a.observe(i)==b.observe(i));
    std::vector<CombatResult> x,y;
    for(auto m:a.state().matches) x.push_back({m,Outcome::AWin,1,1});
    for(auto m:b.state().matches) y.push_back({m,Outcome::Draw,std::nullopt,1});
    a.submit(x); b.submit(y);
    for(int i=0;i<8;++i) CHECK(a.observe(i)==b.observe(i));
    step(a); step(b); CHECK(a.observe(0)!=b.observe(0));
}
int main() {
    try { property_lobbies(); noninterference(); std::cout<<"64 fixed seeds and hidden-state checks\n"; }
    catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}
