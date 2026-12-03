#include "pool_shop.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
using namespace a17;
#define CHECK(x) do { if (!(x)) throw std::runtime_error(std::string(#x) + " at line " + std::to_string(__LINE__)); } while(false)
static Config cfg() { return {{{11,1,3,1},{12,1,1,1},{21,2,4,2}},{{1,{7500,2500,0,0,0}},{2,{0,10000,0,0,0}}},2}; }
static auto starts(Gold gold=100, Count cap=20) { std::array<Start,players> s{}; s.fill({1,gold,cap}); return s; }
static Error act(Pool& p, std::size_t i, Kind k) { return p.apply({i,0,k}); }
static Action buy(Pool& p, std::size_t i, std::size_t s) { auto v=p.observe(i); return {i,0,Kind::buy,s,v.revision,v.shop.at(s).value_or(0)}; }
static std::size_t first(const View& v) { for(std::size_t i=0;i<slots;++i) if(v.shop[i]) return i; throw std::runtime_error("no offer"); }
static void check_ledger(const Pool& p) { CHECK(p.conserved()); for(Id id:{11u,12u,21u}) { auto l=p.audit(id); CHECK(l.available+l.reserved+l.owned==l.total); } }
static void pool_conservation() {
    Pool p(cfg(),starts(),20261203);
    for(int round=0;round<20;++round) for(std::size_t i=0;i<players;++i) {
        CHECK(act(p,i,Kind::refresh)==Error::ok); check_ledger(p);
        auto v=p.observe(i); for(std::size_t s=0;s<slots;++s) if(v.shop[s]) { CHECK(p.apply(buy(p,i,s))==Error::ok); check_ledger(p); }
        for(auto [id,n]:p.observe(i).owned) if(n) { Action a{i,0,Kind::sell}; a.id=id; a.count=n; CHECK(p.apply(a)==Error::ok); check_ledger(p); }
        CHECK(act(p,i,Kind::reroll)==Error::ok); check_ledger(p);
    }
}
static void exhausted_tier_policy() {
    auto c=cfg(); c.roster={{11,1,1,1},{21,2,4,2}}; c.odds_bp[1]={10000,0,0,0,0}; Pool p(c,starts(),42);
    CHECK(act(p,0,Kind::refresh)==Error::ok); auto v=p.observe(0); CHECK(v.shop[0]==11); for(std::size_t s=1;s<slots;++s) CHECK(!v.shop[s]);
    CHECK(act(p,1,Kind::refresh)==Error::ok); for(auto x:p.observe(1).shop) CHECK(!x); CHECK(p.audit(21).available==4); CHECK(p.conserved());
    CHECK(act(p,0,Kind::eliminate)==Error::ok); CHECK(act(p,1,Kind::refresh)==Error::ok); CHECK(p.observe(1).shop[0]==11);
}
static void lock_no_resample() {
    Pool p(cfg(),starts(),42); CHECK(act(p,0,Kind::refresh)==Error::ok); CHECK(act(p,0,Kind::lock)==Error::ok); auto before=p;
    CHECK(act(p,0,Kind::refresh)==Error::ok); CHECK(p==before); CHECK(act(p,0,Kind::reroll)==Error::locked); CHECK(p==before);
    CHECK(act(p,0,Kind::unlock)==Error::ok); CHECK(act(p,0,Kind::reroll)==Error::ok); CHECK(p.observe(0).revision==2); CHECK(p.observe(0).gold==98); check_ledger(p);
}
static void invalid_purchase_atomic() {
    Pool p(cfg(),starts(0),42); CHECK(act(p,0,Kind::refresh)==Error::ok); auto s=first(p.observe(0)); auto before=p; auto a=buy(p,0,s);
    CHECK(p.apply(a)==Error::insufficient_gold); CHECK(p==before); a.revision++; CHECK(p.apply(a)==Error::stale_offer); CHECK(p==before); a=buy(p,0,s); a.id=999; CHECK(p.apply(a)==Error::stale_offer); CHECK(p==before);
    a=buy(p,0,s); a.slot=slots; CHECK(p.apply(a)==Error::invalid_slot); CHECK(p==before);
    Pool q(cfg(),starts(100,0),42); CHECK(act(q,0,Kind::refresh)==Error::ok); auto qb=q; CHECK(q.apply(buy(q,0,first(q.observe(0))))==Error::capacity); CHECK(q==qb);
    Pool r(cfg(),starts(),42); CHECK(act(r,0,Kind::refresh)==Error::ok); auto b=buy(r,0,first(r.observe(0))); CHECK(r.apply(b)==Error::ok); auto rb=r; CHECK(r.apply(b)==Error::empty_slot); CHECK(r==rb); CHECK(act(r,0,Kind::refresh)==Error::ok); rb=r; CHECK(r.apply(b)==Error::stale_offer); CHECK(r==rb);
}
static void elimination_returns_copies() {
    Pool p(cfg(),starts(),42); CHECK(act(p,0,Kind::refresh)==Error::ok); CHECK(p.apply(buy(p,0,first(p.observe(0))))==Error::ok); CHECK(act(p,0,Kind::lock)==Error::ok); CHECK(act(p,0,Kind::eliminate)==Error::ok); CHECK(p.conserved());
    for(Id id:{11u,12u,21u}) { auto l=p.audit(id); CHECK(l.available==l.total && l.reserved==0 && l.owned==0); } auto before=p; CHECK(act(p,0,Kind::refresh)==Error::eliminated); CHECK(act(p,0,Kind::eliminate)==Error::eliminated); CHECK(p==before);
}
static void same_seed_repro() {
    Pool a(cfg(),starts(),77),b(cfg(),starts(),77); for(int r=0;r<30;++r) for(std::size_t i=0;i<players;++i){CHECK(act(a,i,Kind::refresh)==Error::ok); CHECK(act(b,i,Kind::refresh)==Error::ok); CHECK(a==b); CHECK(a.observe(i)==b.observe(i));}
    auto v=a.observe(0); for(int i=0;i<10;++i) CHECK(a.observe(0)==v); CHECK(a==b);
}
static void sampling_distribution() {
    std::array<unsigned,3> n{}; constexpr unsigned N=20000; constexpr std::array<double,3> expected{9.0/16,3.0/16,4.0/16};
    for(unsigned seed=0;seed<N;++seed){Pool p(cfg(),starts(),seed); CHECK(act(p,0,Kind::refresh)==Error::ok); auto x=p.observe(0).shop[0]; CHECK(x.has_value()); auto i=*x==11?0:*x==12?1:*x==21?2:3; CHECK(i<3); ++n[static_cast<std::size_t>(i)]; CHECK(p.conserved());}
    std::cout<<"N="<<N<<" counts="<<n[0]<<","<<n[1]<<","<<n[2]<<"\n";
    for(std::size_t i=0;i<n.size();++i) CHECK(std::abs(double(n[i])/N-expected[i])<=0.02);
}
static void hidden_state_noninterference() {
    Pool a(cfg(),starts(),42),b(cfg(),starts(),77); CHECK(a.observe(0)==b.observe(0)); CHECK(act(a,1,Kind::refresh)==Error::ok); CHECK(act(b,2,Kind::refresh)==Error::ok); CHECK(a.observe(0)==b.observe(0));
    Pool c(cfg(),starts(),42); CHECK(act(c,0,Kind::refresh)==Error::ok); auto d=c; auto v=c.observe(0); CHECK(act(d,1,Kind::refresh)==Error::ok); CHECK(d.observe(0)==v); CHECK(c.observe(0)==d.observe(0)); CHECK(!(c==d));
}
static void contested_action_order() {
    auto c=cfg(); c.roster={{11,1,1,1}}; c.odds_bp[1]={10000,0,0,0,0}; Pool a(c,starts(),42),b=a;
    std::vector<Action> actions{{7,0,Kind::refresh},{0,1,Kind::lock},{0,0,Kind::refresh}}; auto reversed=actions; std::reverse(reversed.begin(),reversed.end()); CHECK(a.apply_batch(actions)==b.apply_batch(reversed)); CHECK(a==b); CHECK(a.observe(0).shop[0]==11); CHECK(a.observe(0).locked); CHECK(!a.observe(7).shop[0]); CHECK(a.conserved());
    auto before=a; bool threw=false; try{a.apply_batch({{1,0,Kind::refresh},{1,0,Kind::lock}});}catch(const std::invalid_argument&){threw=true;} CHECK(threw); CHECK(a==before);
}
static void invalid_config_and_actions() {
    auto invalid=[](Config c, auto s){bool threw=false;try{Pool p(c,s,42);}catch(const std::invalid_argument&){threw=true;}CHECK(threw);};
    auto c=cfg(); c.odds_bp[1]={0,0,0,0,0}; invalid(c,starts()); c=cfg(); c.roster.push_back(c.roster[0]); invalid(c,starts()); c=cfg(); c.roster[0].tier=0; invalid(c,starts()); auto st=starts(); st[0].level=99; invalid(cfg(),st);
    Pool p(cfg(),starts(0),42); auto before=p; CHECK(act(p,8,Kind::refresh)==Error::invalid_player); CHECK(act(p,0,Kind::reroll)==Error::insufficient_gold); Action s{0,0,Kind::sell}; s.id=999; CHECK(p.apply(s)==Error::unknown_champion); s.id=11; s.count=0; CHECK(p.apply(s)==Error::invalid_count); s.count=1; CHECK(p.apply(s)==Error::insufficient_owned); Action l{0,0,Kind::set_level}; l.level=99; CHECK(p.apply(l)==Error::unknown_level); CHECK(p==before);
    auto conf=cfg(); conf.roster={{11,1,2,std::numeric_limits<Gold>::max()}}; conf.odds_bp[1]={10000,0,0,0,0}; Pool q(conf,starts(std::numeric_limits<Gold>::max()),42); CHECK(act(q,0,Kind::refresh)==Error::ok); CHECK(q.apply(buy(q,0,0))==Error::ok); Action sale{0,0,Kind::sell}; sale.id=11; CHECK(q.apply(sale)==Error::ok); CHECK(q.observe(0).gold==std::numeric_limits<Gold>::max()); CHECK(q.conserved());
    l.level=2; CHECK(p.apply(l)==Error::ok); CHECK(act(p,0,Kind::refresh)==Error::ok); for(auto x:p.observe(0).shop) CHECK(!x||*x==21);
}
int main(int argc,char** argv){try{if(argc!=2)throw std::invalid_argument("test name required"); std::string t=argv[1];
#define RUN(n) if(t==#n){n();return 0;}
    RUN(pool_conservation) RUN(exhausted_tier_policy) RUN(lock_no_resample) RUN(invalid_purchase_atomic) RUN(elimination_returns_copies) RUN(same_seed_repro) RUN(sampling_distribution) RUN(hidden_state_noninterference) RUN(contested_action_order) RUN(invalid_config_and_actions)
    throw std::invalid_argument("unknown test");}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
