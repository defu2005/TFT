#include "effects.hpp"
#include <iostream>
#include <limits>
#include <string_view>
using namespace tft::effects;
#define CHECK(x) do { if (!(x)) throw std::runtime_error("check failed: " #x); } while (false)
template<class E, class F> void rejects(F f) { try { f(); } catch (const E&) { return; } throw std::runtime_error("expected rejection"); }
Spec mod(Amount flat, int bp=0, unsigned cap=1) {
    Spec s; s.cap=cap; s.mod=Modifier{Stat::ad,flat,bp}; return s;
}
Spec tick(Time period, ActionKind kind, Amount amount) {
    Spec s; s.periodic=Periodic{period,Action{kind,Recipient::owner,amount}}; return s;
}
void expiry_boundary() {
    Engine e({1,2}); Budget b(10); Key k{2,1,1};
    e.apply(k,mod(200),100,Mode::replace);
    CHECK(e.modified(2,Stat::ad,1000)==1200);
    CHECK(e.next_due()==99+1);
    e.advance(99,b); CHECK(e.stacks(k)==1);
    e.advance(100,b); CHECK(e.stacks(k)==0); CHECK(e.modified(2,Stat::ad,1000)==1000);
    CHECK(!e.next_due());
}
void stack_cap() {
    Engine e({1,2}); Budget b(10); Key k{2,1,7};
    auto s=mod(10,0,3);
    for(int i=0;i<5;++i) e.apply(k,s,10,Mode::stack);
    CHECK(e.stacks(k)==3); CHECK(e.modified(2,Stat::ad,100)==130);
    e.advance(9,b); e.apply(k,s,10,Mode::stack);
    e.advance(10,b); CHECK(e.stacks(k)==3);
    e.advance(19,b); CHECK(e.stacks(k)==0);
}
void refresh_replace() {
    Engine e({1,2}); Budget b(20); Key k{2,1,3};
    auto s=tick(4,ActionKind::heal,10); s.cap=2;
    e.apply(k,s,9,Mode::stack); e.apply(k,s,9,Mode::stack);
    e.advance(3,b); e.apply(k,s,10,Mode::refresh);
    CHECK(e.stacks(k)==2);
    auto a=e.advance(4,b); CHECK(a.size()==1 && a[0].amount==20 && a[0].time==4);
    e.apply(k,tick(4,ActionKind::shield,7),10,Mode::replace);
    CHECK(e.stacks(k)==1); CHECK(e.advance(7,b).empty());
    a=e.advance(8,b); CHECK(a.size()==1 && a[0].amount==7 && a[0].kind==ActionKind::shield);
}
void source_cleanup() {
    Engine e({1,2,3}); Budget b(10);
    e.apply({2,1,1},mod(20),50,Mode::replace);
    e.apply({1,2,2},tick(5,ActionKind::heal,10),50,Mode::replace);
    e.apply({2,3,1},mod(30),50,Mode::replace);
    e.remove_unit(1); CHECK(e.stacks({2,1,1})==0); CHECK(e.stacks({1,2,2})==0);
    CHECK(e.modified(2,Stat::ad,100)==130); CHECK(e.advance(10,b).empty());
    rejects<std::invalid_argument>([&]{e.apply({2,1,1},mod(10),10,Mode::replace);});
}
void cc_immunity() {
    Spec stun; stun.cc=Status::stun; Spec immunity; immunity.immune=Status::stun;
    Engine e({1,2}); Budget b(10);
    e.apply({2,1,1},stun,10,Mode::replace); CHECK(e.has_status(2,Status::stun));
    e.apply({2,2,2},immunity,4,Mode::replace); CHECK(!e.has_status(2,Status::stun));
    CHECK(e.apply({2,1,3},stun,20,Mode::replace)==Apply::blocked);
    CHECK(e.stacks({2,1,3})==0);
    e.advance(4,b); CHECK(e.has_status(2,Status::stun));
    e.advance(10,b); CHECK(!e.has_status(2,Status::stun));
    Config c; c.immunity=Immunity::block_only; Engine f({1,2},c);
    f.apply({2,1,1},stun,10,Mode::replace); f.apply({2,2,2},immunity,4,Mode::replace);
    CHECK(f.has_status(2,Status::stun)); CHECK(f.apply({2,1,3},stun,5,Mode::replace)==Apply::blocked);
}
void trigger_cycle_budget() {
    Engine e({1}); Spec s; s.trigger=Trigger{EventKind::hit,Role::actor,Action{ActionKind::emit,Recipient::owner,0,EventKind::hit}};
    e.apply({1,1,1},s,10,Mode::replace); Budget b(9);
    rejects<std::length_error>([&]{e.dispatch({EventKind::hit,1,1},b);});
    CHECK(b.remaining==0); CHECK(e.stacks({1,1,1})==1);
    CHECK(e.now()==0);
}
void modifier_order() {
    Engine a({1,2}); Config c; c.order=Order::percent_then_flat; Engine b({1,2},c);
    for(auto* e:{&a,&b}) {e->apply({1,2,1},mod(200,5000),10,Mode::replace); e->apply({1,1,2},mod(0,2500),10,Mode::replace);}
    CHECK(a.modified(1,Stat::ad,1000)==2100); CHECK(b.modified(1,Stat::ad,1000)==1950);
    CHECK(a.modified(2,Stat::ad,1000)==1000);
}
void periodic_order() {
    Engine e({1,2}); Budget b(20);
    e.apply({2,1,2},tick(3,ActionKind::heal,20),6,Mode::replace);
    e.apply({1,2,1},tick(3,ActionKind::damage,10),7,Mode::replace);
    CHECK(e.next_due()==3);
    auto a=e.advance(7,b);
    CHECK(a.size()==3); CHECK(a[0].time==3 && a[0].recipient==1); CHECK(a[1].time==3 && a[1].recipient==2); CHECK(a[2].time==6 && a[2].recipient==1);
    CHECK(!e.next_due()); CHECK(e.advance(8,b).empty());
}
void trigger_roles() {
    Engine e({1,2,3}); Budget b(20);
    Spec s; s.trigger=Trigger{EventKind::hit,Role::actor,Action{ActionKind::heal,Recipient::owner,8}};
    e.apply({1,3,1},s,10,Mode::replace);
    s.trigger=Trigger{EventKind::cast,Role::target,Action{ActionKind::shield,Recipient::actor,9}};
    e.apply({2,3,2},s,10,Mode::replace);
    s.trigger=Trigger{EventKind::death,Role::actor,Action{ActionKind::damage,Recipient::target,10}};
    e.apply({2,3,3},s,10,Mode::replace);
    CHECK(e.dispatch({EventKind::hit,2,1},b).empty());
    auto a=e.dispatch({EventKind::hit,1,2},b); CHECK(a.size()==1 && a[0].recipient==1 && a[0].source==3 && a[0].amount==8);
    a=e.dispatch({EventKind::cast,1,2},b); CHECK(a.size()==1 && a[0].recipient==1 && a[0].kind==ActionKind::shield);
    a=e.dispatch({EventKind::death,2,1},b); CHECK(a.size()==1 && a[0].recipient==1 && a[0].kind==ActionKind::damage);
    e.remove_unit(2); rejects<std::invalid_argument>([&]{e.dispatch({EventKind::death,2,1},b);});
}
void hooks() {
    Engine e({1,2}); Budget b(20);
    Spec s; s.trigger=Trigger{EventKind::hit,Role::actor,Action{ActionKind::emit,Recipient::target,0,EventKind::cast}};
    e.apply({1,1,1},s,20,Mode::replace);
    s.trigger=Trigger{EventKind::cast,Role::target,Action{ActionKind::shield,Recipient::owner,30}};
    e.apply({2,2,2},s,20,Mode::replace);
    auto a=e.dispatch({EventKind::hit,1,2},b);
    CHECK(a.size()==1 && a[0].recipient==2 && a[0].kind==ActionKind::shield && a[0].amount==30 && a[0].time==0);
    CHECK(b.remaining==16);
}
void invalid_input() {
    rejects<std::invalid_argument>([]{Engine e({1,1});});
    rejects<std::invalid_argument>([]{Budget b(0);});
    Config c; c.max_active=1; Engine e({1,2},c); Budget b(10); Key k{1,2,1};
    rejects<std::invalid_argument>([&]{e.apply(k,mod(1),0,Mode::replace);});
    rejects<std::invalid_argument>([&]{e.apply({9,1,1},mod(1),1,Mode::replace);});
    rejects<std::invalid_argument>([&]{e.apply(k,mod(1,0,0),1,Mode::replace);});
    rejects<std::invalid_argument>([&]{e.apply(k,tick(0,ActionKind::heal,1),1,Mode::replace);});
    rejects<std::invalid_argument>([&]{e.apply(k,tick(1,ActionKind::heal,-1),1,Mode::replace);});
    rejects<std::invalid_argument>([&]{e.apply(k,Spec{},1,Mode::replace);});
    rejects<std::invalid_argument>([&]{e.apply(k,mod(1),1,static_cast<Mode>(99));});
    e.apply(k,mod(10),10,Mode::replace);
    rejects<std::invalid_argument>([&]{e.apply(k,mod(11),10,Mode::refresh);});
    rejects<std::length_error>([&]{e.apply({2,1,2},mod(10),10,Mode::replace);});
    CHECK(e.modified(1,Stat::ad,100)==110);
    e.advance(1,b); rejects<std::invalid_argument>([&]{e.advance(0,b);});
    rejects<std::invalid_argument>([&]{e.modified(9,Stat::ad,1);});
}
void overflow() {
    Engine e({1}); Budget b(10); const auto m=std::numeric_limits<Amount>::max();
    e.apply({1,1,1},mod(1),10,Mode::replace);
    rejects<std::overflow_error>([&]{e.modified(1,Stat::ad,m);});
    e.apply({1,1,1},mod(0,10000),10,Mode::replace);
    rejects<std::overflow_error>([&]{e.modified(1,Stat::ad,m);});
    CHECK(e.modified(1,Stat::ad,100)==200);
    e.advance(m-1,b);
    rejects<std::overflow_error>([&]{e.apply({1,1,1},mod(1),2,Mode::replace);});
    CHECK(e.stacks({1,1,1})==0);
    e.apply({1,1,2},tick(2,ActionKind::heal,1),1,Mode::replace);
    CHECK(e.advance(m,b).empty());
}
void bounded_advance() {
    Engine e({1}); Budget b(3); Key k{1,1,1};
    e.apply(k,tick(1,ActionKind::heal,1),100,Mode::replace);
    rejects<std::length_error>([&]{e.advance(50,b);});
    CHECK(e.now()==0 && e.next_due()==1 && e.stacks(k)==1 && b.remaining==0);
    Budget retry(100); auto a=e.advance(50,retry); CHECK(a.size()==50 && a.front().time==1 && a.back().time==50);
}
void deterministic_properties() {
    // All 81 combinations: independent small integer arithmetic and time boundaries.
    for(int duration=1;duration<=9;++duration) for(int cap=1;cap<=9;++cap) {
        Engine a({1,2}), b({2,1}); Budget ba(100), bb(100); Key k{2,1,1};
        auto s=tick(1,ActionKind::damage,7); s.cap=static_cast<unsigned>(cap);
        for(int i=0;i<10;++i){a.apply(k,s,duration,Mode::stack); b.apply(k,s,duration,Mode::stack);}
        auto x=a.advance(duration,ba); auto y=b.advance(duration,bb);
        CHECK(x==y && x.size()==static_cast<std::size_t>(duration-1));
        for(std::size_t i=0;i<x.size();++i) CHECK(x[i].time==static_cast<Time>(i+1) && x[i].amount==7*cap);
        CHECK(a.stacks(k)==0 && b.stacks(k)==0);
    }
}
void explicit_cleanup() {
    std::vector<Unit> ids{0,1,2}; Engine e(ids); Budget b(10);
    Spec immune; immune.immune=Status::root;
    e.apply({1,0,1},immune,10,Mode::replace);
    e.apply({1,2,1},mod(7),10,Mode::replace);
    CHECK(e.is_immune(1,Status::root));
    CHECK(e.erase({1,0,1})); CHECK(!e.erase({1,0,1}));
    CHECK(!e.is_immune(1,Status::root)); CHECK(e.modified(1,Stat::ad,100)==107);
    e.advance(10,b); CHECK(!e.erase({1,2,1}));
}
void ordering_options() {
    Config c; c.tie=TieOrder::descending; c.expiry=Expiry::include_last_tick;
    Engine e({1,2},c); Budget b(30);
    e.apply({1,2,1},tick(5,ActionKind::damage,1),5,Mode::replace);
    e.apply({2,1,2},tick(5,ActionKind::heal,2),5,Mode::replace);
    Spec s; s.trigger=Trigger{EventKind::hit,Role::actor,Action{ActionKind::heal,Recipient::owner,3}};
    e.apply({1,1,3},s,5,Mode::replace);
    s.trigger->action.amount=4; e.apply({1,2,4},s,5,Mode::replace);
    auto a=e.dispatch({EventKind::hit,1,2},b);
    CHECK(a.size()==2 && a[0].amount==4 && a[1].amount==3);
    a=e.advance(5,b); CHECK(a.size()==2 && a[0].recipient==2 && a[1].recipient==1);
    CHECK(e.dispatch({EventKind::hit,1,2},b).empty());
    CHECK(!e.next_due());
}
void signed_rounding() {
    Engine e({1});
    const auto lo=std::numeric_limits<Amount>::min(), hi=std::numeric_limits<Amount>::max();
    CHECK(e.modified(1,Stat::armor,lo)==lo); CHECK(e.modified(1,Stat::armor,hi)==hi);
    auto s=mod(0,-5000); s.mod->stat=Stat::armor;
    e.apply({1,1,1},s,10,Mode::replace);
    CHECK(e.modified(1,Stat::armor,-3)==-1); CHECK(e.modified(1,Stat::armor,3)==1);
    e.apply({1,1,2},s,10,Mode::replace);
    CHECK(e.modified(1,Stat::armor,-3)==0);
    e.apply({1,1,3},s,10,Mode::replace);
    CHECK(e.modified(1,Stat::armor,10)==0);
}
int main(int argc,char** argv) {
    if(argc!=2) return 2;
    try {
        std::string_view name=argv[1];
#define RUN(x) if(name==#x) { x(); return 0; }
        RUN(expiry_boundary) RUN(stack_cap) RUN(refresh_replace) RUN(source_cleanup) RUN(cc_immunity) RUN(trigger_cycle_budget) RUN(modifier_order) RUN(periodic_order) RUN(trigger_roles) RUN(hooks) RUN(invalid_input) RUN(overflow) RUN(bounded_advance) RUN(deterministic_properties) RUN(explicit_cleanup) RUN(ordering_options) RUN(signed_rounding)
        return 2;
    } catch(const std::exception& e) {std::cerr<<argv[1]<<": "<<e.what()<<'\n'; return 1;}
}
