#include "critic.hpp"
#include <algorithm>
#include <iostream>
#include <limits>
#include <random>
#include <stdexcept>
#include <string_view>
#include <type_traits>
using namespace a19;
using namespace a19::mock;
#define CHECK(x) do { if (!(x)) throw std::runtime_error(#x); } while(false)
template<class F> void rejects(F f) {
    try { f(); } catch(const std::invalid_argument&) { return; }
    throw std::runtime_error("expected invalid_argument");
}
struct Fixture {
    World w{}; View v{};
    Fixture() {
        v.viewer=2; v.episode=12; v.now=100;
        v.rules.nominal_pool[0]=20;
        v.sight[1]={true,true,true,true,GoldSignal::normal_visible_interest};
        v.sight[3].gold=GoldSignal::normal_visible_interest;
        w.players[2].gold=37; w.players[2].level=2;
        w.players[2].formation.board[0]=Unit{1,1,{7,0,0}};
        w.players[2].formation.bench[0]=Unit{1,1,{}};
        w.players[2].shop[0]=Offer{1,3};
        w.players[1].gold=37; w.players[1].hp=81; w.players[1].level=4;
        w.players[1].formation.board[4]=Unit{1,2,{8,0,0}};
        w.players[1].formation.bench[0]=Unit{2,1,{}};
        w.players[1].formation.traits[0]=2;
        w.players[1].shop[4]=Offer{8,5}; w.players[3].gold=53;
        w.true_pool[0]=1; w.seed=123; w.hidden_rng[0]=456;
    }
    Observation get(const Observation* prev=nullptr) const { return project(w,v,prev); }
};
template<class T> concept HasShop=requires(T t) { t.shop; };
template<class T> concept HasExactGold=requires(T t) { t.gold; };
template<class T> concept HasSeed=requires(T t) { t.seed; };
template<class T> concept HasRng=requires(T t) { t.hidden_rng; };
template<class T> concept HasFuture=requires(T t) { t.future_matches; };
static_assert(!HasShop<Opponent> && !HasShop<Formation> && !HasExactGold<Opponent>);
static_assert(!HasSeed<Observation> && !HasRng<Observation> && !HasFuture<Observation>);
static_assert(!std::is_convertible_v<World,Observation>);
static_assert(!std::is_convertible_v<training::PrivilegedCriticState,Observation>);
void gold_37_opponent_interval_30_39() {
    Fixture f; const auto o=f.get();
    CHECK(o.own.gold==37); CHECK(o.opponents[1].gold_band.has_value());
    CHECK((o.opponents[1].gold_band->value==GoldBand{30,39}));
    CHECK(o.opponents[1].gold_band->at==100);
    CHECK(o.opponents[1].hp->value==81 && o.opponents[1].level->value==4);
    CHECK(o.opponents[1].scout->value==f.w.players[1].formation);
    CHECK(o.own.shop==f.w.players[2].shop);
}
void gold_50_plus() {
    Fixture f;
    for (Gold g : {Gold{50},Gold{51},Gold{900},std::numeric_limits<Gold>::max()}) {
        f.w.players[1].gold=g; const auto o=f.get();
        CHECK((o.opponents[1].gold_band->value==GoldBand{50,std::nullopt}));
    }
    f.w.players[1].gold=49;
    CHECK((f.get().opponents[1].gold_band->value==GoldBand{40,49}));
}
void opponent_shop_absent() {
    Fixture f; const auto a=f.get();
    for(int i=0;i<seats;++i) if(i!=f.v.viewer) {
        f.w.players[i].shop.fill(Offer{-1,-1});
        f.w.players[i].shop_locked=true;
        f.w.players[i].xp=-10;
    }
    const auto b=f.get(); CHECK(a==b); CHECK(legal_mask(a)==legal_mask(b));
}
void hidden_state_noninterference() {
    Fixture f; const auto prev=f.get(); f.v.now=101;
    const auto a=f.get(&prev); const auto mask=legal_mask(a);
    std::mt19937_64 rng(0xA19); // fixed before implementation
    for(int n=0;n<256;++n) {
        f.w.seed=rng(); f.w.true_pool.fill(int(rng()%1000));
        for(int i=0;i<seats;++i) {
            f.w.hidden_rng[i]=rng(); f.w.future_matches[i]=int(rng()%seats);
            if(i==f.v.viewer) continue;
            f.w.players[i].shop.fill(Offer{int(rng()%8)+1,int(rng()%100)+1});
            f.w.players[i].xp=int(rng()%1000); f.w.players[i].shop_locked=bool(rng()%2);
            if(i==1) { f.w.players[i].gold=30+Gold(rng()%10); continue; }
            f.w.players[i].gold=i==3?50+Gold(rng()%10000):-1;
            f.w.players[i].hp=-1; f.w.players[i].level=-1;
            f.w.players[i].formation.board.fill(Unit{-1,-1,{}});
            f.w.players[i].formation.bench.fill(Unit{int(rng()%8)+1,1,{}});
            f.w.players[i].formation.traits.fill(int(rng()%10));
        }
        const auto b=f.get(&prev); CHECK(a==b); CHECK(mask==legal_mask(b));
    }
    f.w.players[1].gold=40; CHECK(a!=f.get(&prev)); // positive control
    f.w.players[1].gold=37; f.w.players[2].gold=0;
    CHECK(mask!=legal_mask(f.get(&prev))); // visible own funds affect actions
}
void scouter_staleness() {
    Fixture f; const auto a=f.get();
    f.v.now=101; f.v.sight[1]={};
    f.w.players[1].formation.board[4]=Unit{3,3,{9,0,0}};
    f.w.players[1].formation.bench[0].reset();
    f.w.players[1].formation.traits[0]=7; f.w.players[1].gold=4;
    const auto b=f.get(&a);
    CHECK(b.opponents[1].scout==a.opponents[1].scout);
    CHECK(b.opponents[1].scout->at==100 && b.now-b.opponents[1].scout->at==1);
    CHECK(b.opponents[1].gold_band==a.opponents[1].gold_band);
    CHECK(b.opponents[1].hp==a.opponents[1].hp);
    CHECK(!legal_mask(b).scout[1]); CHECK(b.pool[0].observed_copies==2);
    f.v.now=102; f.v.sight[1].can_scout=true;
    const auto c=f.get(&b); CHECK(c.opponents[1].scout==b.opponents[1].scout);
    CHECK(legal_mask(c).scout[1]);
    f.v.now=103; f.v.sight[1].observe_scout=true;
    const auto d=f.get(&c); CHECK(d.opponents[1].scout->at==103);
    CHECK(d.opponents[1].scout->value==f.w.players[1].formation);
    CHECK(d.opponents[1].scout->value!=a.opponents[1].scout->value);
}
void no_seed_leak() {
    Fixture f; const auto a=f.get(); const auto privileged=training::for_critic(f.w);
    f.w.seed=std::numeric_limits<std::uint64_t>::max(); f.w.hidden_rng.fill(0);
    f.w.future_matches.fill(7); f.w.true_pool.fill(999);
    const auto b=f.get(); CHECK(a==b); CHECK(legal_mask(a)==legal_mask(b));
    CHECK(privileged.world!=training::for_critic(f.w).world);
}
void unknown_vs_zero() {
    Fixture f; f.w.players[1].hp=0; f.w.players[1].gold=0;
    f.w.players[4].gold=0; f.w.players[4].hp=0;
    f.v.sight[4].gold=GoldSignal::unknown;
    const auto o=f.get(); CHECK(o.opponents[1].hp->value==0);
    CHECK((o.opponents[1].gold_band->value==GoldBand{0,9}));
    CHECK(!o.opponents[4].gold_band && !o.opponents[4].hp && !o.opponents[4].scout);
    CHECK(o.opponents[2]==Opponent{}); CHECK(!o.pool[1].nominal_minus_observed);
}
void invalid_visible_input() {
    Fixture f; f.v.viewer=8; rejects([&]{f.get();}); f.v.viewer=2;
    f.v.sight[1].can_scout=false; rejects([&]{f.get();}); f.v.sight[1].can_scout=true;
    f.w.players[1].gold=-1; rejects([&]{f.get();}); f.w.players[1].gold=37;
    f.w.players[1].formation.board[4]->stars=0; rejects([&]{f.get();});
    f.v.sight[1].observe_scout=false; f.get(); // invalid hidden formation ignored
    f.w.players[2].gold=-1; rejects([&]{f.get();}); f.w.players[2].gold=37;
    f.w.players[2].shop[0]->price=0; rejects([&]{f.get();}); f.w.players[2].shop[0]->price=3;
    f.v.rules.roll_cost=0; rejects([&]{f.get();});
}
void history_boundary() {
    Fixture f; const auto a=f.get(); rejects([&]{f.get(&a);});
    f.v.now=99; rejects([&]{f.get(&a);}); f.v.now=101;
    f.v.episode++; rejects([&]{f.get(&a);}); f.v.episode--;
    f.v.viewer=1; rejects([&]{f.get(&a);}); f.v.viewer=2;
    auto bad=a; bad.opponents[1].scout->at=102; rejects([&]{f.get(&bad);});
    f.v.now=std::numeric_limits<Tick>::max(); f.get(&a);
}
void legal_mask_test() {
    Fixture f; f.w.players[2].gold=3; f.w.players[2].shop[1]=Offer{2,4};
    auto o=f.get(); auto m=legal_mask(o);
    CHECK(m.wait && m.roll && !m.xp && m.toggle_lock && m.buy[0] && !m.buy[1] && !m.buy[2]);
    CHECK(m.sell[0] && m.sell[board_slots] && !m.sell[1]);
    CHECK(m.move[board_slots][1] && m.move[0][board_slots] && !m.move[0][0]);
    CHECK(!m.move[1][0] && m.scout[1] && !m.scout[2]);
    f.w.players[2].formation.board[1]=Unit{2,1,{}}; m=legal_mask(f.get());
    CHECK(!m.move[board_slots][2] && m.move[board_slots][0]);
    f.w.players[2].formation.bench.fill(Unit{}); m=legal_mask(f.get());
    CHECK(!m.buy[0]); f.v.phase=Phase::combat; m=legal_mask(f.get());
    ActionMask only_scout; only_scout.scout[1]=true; CHECK(m==only_scout);
    f.v.phase=Phase::finished; CHECK(legal_mask(f.get())==ActionMask{});
    f.v.phase=Phase::planning; f.w.players[2].hp=0; CHECK(legal_mask(f.get())==ActionMask{});
    f.w.players[2].hp=100; f.w.players[2].gold=100; f.w.players[2].level=10;
    CHECK(!legal_mask(f.get()).xp);
}
void pool_estimate() {
    Fixture f; const auto a=f.get();
    CHECK(a.pool[0].observed_copies==5 && a.pool[0].nominal_minus_observed==15);
    CHECK(a.pool[1].observed_copies==1 && !a.pool[1].nominal_minus_observed);
    f.w.true_pool.fill(0); CHECK(a==f.get());
    f.v.rules.nominal_pool[0]=4; CHECK(!f.get().pool[0].nominal_minus_observed);
    f.v.rules.nominal_pool[0]=5; CHECK(f.get().pool[0].nominal_minus_observed==0);
}
int main(int argc,char** argv) {
    if(argc!=2) return 2;
    const std::string_view n=argv[1];
    try {
        if(n=="gold_37_opponent_interval_30_39") gold_37_opponent_interval_30_39();
        else if(n=="gold_50_plus") gold_50_plus();
        else if(n=="opponent_shop_absent") opponent_shop_absent();
        else if(n=="hidden_state_noninterference") hidden_state_noninterference();
        else if(n=="scouter_staleness") scouter_staleness();
        else if(n=="no_seed_leak") no_seed_leak();
        else if(n=="unknown_vs_zero") unknown_vs_zero();
        else if(n=="invalid_visible_input") invalid_visible_input();
        else if(n=="history_boundary") history_boundary();
        else if(n=="legal_mask") legal_mask_test();
        else if(n=="pool_estimate") pool_estimate();
        else return 2;
    } catch(const std::exception& e) { std::cerr<<n<<": "<<e.what()<<'\n'; return 1; }
    std::cout<<n<<": ok\n"; return 0;
}
