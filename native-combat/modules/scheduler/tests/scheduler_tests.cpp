#include "tft/scheduler.hpp"
#include <algorithm>
#include <array>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string_view>
#include <tuple>
#include <vector>
using namespace tft::a08;
#define CHECK(x) do { if (!(x)) throw std::runtime_error(#x); } while (false)
template<class F> void rejects(F fn) {
    try { fn(); } catch (const std::invalid_argument&) { return; }
    throw std::runtime_error("expected invalid_argument");
}
Event take(Queue& q, Time deadline=100) {
    auto step=q.next(deadline); CHECK(step.stop==Stop::event); CHECK(step.event.has_value());
    return *step.event;
}
void seed_same_stream() {
    // SplitMix64 known-answer vector, independent of the implementation.
    Rng a(0), b(0);
    for (auto want : {0xe220a8397b1dcdafULL,0x6e789e6aa1b965f4ULL,0x06c45d188009454fULL}) {
        CHECK(a.next()==want); CHECK(b.next()==want);
    }
    Rng c(0); CHECK(c.bounded(10)==5); CHECK(c.bounded(10)==0);
    CHECK(c.bounded(1)==0); rejects([&]{c.bounded(0);});
    Rng d(1); CHECK(d.next()!=0xe220a8397b1dcdafULL);
    // For bound 2^63+1, the next two draws fall below the rejection threshold.
    Rng wide(0); CHECK(wide.bounded(0x8000000000000001ULL)==0x6220a8397b1dcdaeULL);
    CHECK(wide.bounded(0x8000000000000001ULL)==0x788bb8a8724c81ebULL);
}
void named_substream_isolation() {
    RngBank a(42), b(42), c(43);
    for (int i=0;i<200;++i) a.next(Stream::crit);
    for (int i=0;i<20;++i) CHECK(a.next(Stream::target)==b.next(Stream::target));
    RngBank d(42), e(42);
    CHECK(d.next(Stream::crit)!=e.next(Stream::target));
    CHECK(c.next(Stream::crit)!=e.next(Stream::crit));
    rejects([&]{a.next(static_cast<Stream>(255));});
    RngBank f(42), g(42);
    CHECK(f.bounded(Stream::crit,7)==2);
    for(int i=0;i<100;++i) CHECK(f.bounded(Stream::crit,7)<7);
    for(int i=0;i<20;++i) CHECK(f.bounded(Stream::shop,100)==g.bounded(Stream::shop,100));
    rejects([&]{f.bounded(Stream::crit,0);});
}
void cancel_stale_event() {
    Queue q(Order::phase_ascending,10);
    auto old=q.token(7); q.schedule(5,1,Kind::ready,1,2,old);
    q.schedule(6,1,Kind::ready,3,2,q.token(8));
    q.cancel(7); auto fresh=q.token(7); CHECK(fresh.generation==1);
    rejects([&]{q.schedule(5,1,Kind::ready,1,2,old);});
    q.schedule(7,1,Kind::ready,1,2,fresh);
    CHECK(take(q).actor==3); CHECK(q.popped()==2); CHECK(q.stale()==1);
    CHECK(take(q).key.time==7); CHECK(q.next(100).stop==Stop::drained);
}
void simultaneous_lethal_policy() {
    const std::array hits{Lethal{0,1,Kind::hit},Lethal{1,0,Kind::hit}};
    std::vector<bool> alive{true,true};
    apply_lethal_group(alive,hits,Tie::serial,Projectile::cancel_on_source_death);
    CHECK(alive[0] && !alive[1]); CHECK(outcome(alive[0],alive[1],Stop::event)==Outcome::team0_win);
    alive={true,true};
    apply_lethal_group(alive,hits,Tie::snapshot,Projectile::cancel_on_source_death);
    CHECK(!alive[0] && !alive[1]); CHECK(outcome(alive[0],alive[1],Stop::event)==Outcome::draw);
    const std::array shots{Lethal{0,1,Kind::hit},Lethal{1,0,Kind::projectile}};
    alive={true,true}; apply_lethal_group(alive,shots,Tie::serial,Projectile::persist);
    CHECK(!alive[0] && !alive[1]);
    alive={true,true}; apply_lethal_group(alive,shots,Tie::serial,Projectile::cancel_on_source_death);
    CHECK(alive[0] && !alive[1]);
    alive={false,true}; apply_lethal_group(alive,shots,Tie::snapshot,Projectile::persist);
    CHECK(!alive[0] && alive[1]); // dead target cannot be killed again
}
void zero_delay_budget() {
    Queue q(Order::fifo,4); q.schedule(0,0,Kind::ready,1,2);
    for (int i=0;i<4;++i) { CHECK(take(q).key.time==0); q.schedule(0,0,Kind::ready,1,2); }
    CHECK(q.next(100).stop==Stop::budget); CHECK(q.popped()==4);
    CHECK(q.next(100).stop==Stop::budget);
    Queue stale(Order::fifo,2); auto t=stale.token(1);
    for(int i=0;i<3;++i) stale.schedule(0,0,Kind::hit,1,2,t);
    stale.cancel(1); CHECK(stale.next(10).stop==Stop::budget);
    CHECK(stale.popped()==2 && stale.stale()==2);
}
void timeout_distinct_draw() {
    Queue q(Order::fifo,5); q.schedule(11,0,Kind::hit,1,2);
    CHECK(q.next(10).stop==Stop::timeout); CHECK(q.now()==10); CHECK(q.popped()==0);
    CHECK(outcome(true,true,Stop::timeout)==Outcome::timeout);
    CHECK(outcome(false,false,Stop::timeout)==Outcome::draw);
    CHECK(outcome(true,true,Stop::drained)==Outcome::stalled);
    CHECK(outcome(true,true,Stop::budget)==Outcome::budget_exhausted);
    CHECK(outcome(false,true,Stop::event)==Outcome::team1_win);
    CHECK(outcome(true,true,Stop::event)==Outcome::ongoing);
    CHECK(take(q,11).key.time==11); CHECK(q.next(11).stop==Stop::drained);
}
void stable_order() {
    for (auto order : {Order::fifo,Order::phase_ascending,Order::phase_descending}) {
        Queue q(order,10);
        q.schedule(8,2,Kind::ready,1,2); q.schedule(8,1,Kind::hit,2,1);
        q.schedule(8,1,Kind::hit,3,1); q.schedule(3,9,Kind::death,4,1); q.schedule(8,3,Kind::ready,5,1);
        CHECK(take(q).actor==4);
        if(order==Order::phase_ascending) { CHECK(take(q).actor==2); CHECK(take(q).actor==3); CHECK(take(q).actor==1); CHECK(take(q).actor==5); }
        else if(order==Order::phase_descending) { CHECK(take(q).actor==5); CHECK(take(q).actor==1); CHECK(take(q).actor==2); CHECK(take(q).actor==3); }
        else { CHECK(take(q).actor==1); CHECK(take(q).actor==2); CHECK(take(q).actor==3); CHECK(take(q).actor==5); }
        CHECK(q.next(100).stop==Stop::drained);
    }
    Queue q(Order::phase_ascending,5); q.schedule(5,2,Kind::hit,1,2); take(q);
    rejects([&]{q.schedule(5,1,Kind::ready,1,2);});
    q.schedule(5,2,Kind::hit,2,1); CHECK(take(q).actor==2);
    Queue r(Order::phase_descending,5); r.schedule(5,1,Kind::hit,1,2); take(r);
    rejects([&]{r.schedule(5,2,Kind::hit,1,2);});
    r.schedule(5,0,Kind::hit,1,2); CHECK(take(r).key.phase==0);
}
void invalid_input() {
    rejects([]{Queue q(Order::fifo,0);});
    rejects([]{Queue q(static_cast<Order>(255),1);});
    Queue q(Order::fifo,10);
    rejects([&]{q.schedule(-1,0,Kind::hit,1,2);});
    rejects([&]{q.schedule(0,0,static_cast<Kind>(255),1,2);});
    q.schedule(6,0,Kind::hit,1,2); take(q);
    rejects([&]{q.schedule(5,0,Kind::hit,1,2);}); rejects([&]{q.next(5);});
    CHECK(checked_add(8,3)==11);
    rejects([]{checked_add(0,-1);}); rejects([]{checked_add(-1,2);});
    rejects([]{checked_add(std::numeric_limits<Time>::max(),1);});
    std::vector<bool> alive{true,true}; const std::array bad{Lethal{0,1,Kind::hit},Lethal{2,0,Kind::hit}};
    rejects([&]{apply_lethal_group(alive,bad,Tie::serial,Projectile::persist);}); CHECK(alive[0]&&alive[1]);
    const std::array wrong{Lethal{0,1,Kind::ready}};
    rejects([&]{apply_lethal_group(alive,wrong,Tie::serial,Projectile::persist);});
}
void serialization() {
    Event e{{42,7,18446744073709551615ULL},Kind::projectile,4000000000U,2,Token{9,11}};
    CHECK(serialize(e)=="42\t7\t18446744073709551615\tprojectile\t4000000000\t2\t9\t11\n");
    Queue q(Order::fifo,4); q.schedule(0,1,Kind::death,0,2);
    CHECK(serialize(take(q))=="0\t1\t0\tdeath\t0\t2\t-\t-\n");
    rejects([&]{serialize(Event{{-1,0,0},Kind::hit,1,2,{}});});
    // Actual serialized randomized trace, emitted for byte-for-byte compiler comparison.
    Queue trace(Order::phase_ascending,128); Rng rng(20261203);
    for(std::uint32_t i=0;i<128;++i) {
        const auto time=static_cast<Time>(rng.bounded(20));
        const auto phase=static_cast<std::uint16_t>(rng.bounded(4));
        trace.schedule(time,phase,Kind::hit,i,0);
    }
    for(int i=0;i<128;++i) std::cout<<serialize(take(trace));
}
void stress() {
    // Independent ordering oracle: sort plain tuples, not the queue comparator.
    constexpr std::uint32_t n=50000;
    Queue q(Order::phase_ascending,n); Rng rng(123);
    std::vector<std::tuple<Time,std::uint16_t,std::uint64_t>> expected;
    expected.reserve(n);
    for(std::uint32_t i=0;i<n;++i) {
        Time t=static_cast<Time>(rng.bounded(1000)); auto p=static_cast<std::uint16_t>(rng.bounded(8));
        q.schedule(t,p,Kind::hit,i,0); expected.emplace_back(t,p,i);
    }
    std::sort(expected.begin(),expected.end());
    for(const auto& want:expected) { auto e=take(q,1000); CHECK(std::make_tuple(e.key.time,e.key.phase,e.key.sequence)==want); }
    CHECK(q.next(1000).stop==Stop::drained && q.popped()==n && q.stale()==0);
}
int main(int argc,char** argv) {
    const std::pair<std::string_view,void(*)()> cases[]={{"seed_same_stream",seed_same_stream},{"named_substream_isolation",named_substream_isolation},{"cancel_stale_event",cancel_stale_event},{"simultaneous_lethal_policy",simultaneous_lethal_policy},{"zero_delay_budget",zero_delay_budget},{"timeout_distinct_draw",timeout_distinct_draw},{"stable_order",stable_order},{"invalid_input",invalid_input},{"serialization",serialization},{"stress",stress}};
    if(argc!=2) return 2;
    try { for(const auto& [name,fn]:cases) if(name==argv[1]) { fn(); std::cout<<name<<" PASS\n"; return 0; } }
    catch(const std::exception& e) { std::cerr<<argv[1]<<": "<<e.what()<<'\n'; return 1; }
    return 2;
}
