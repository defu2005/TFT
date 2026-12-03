#include "movement.hpp"
#include <algorithm>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
using namespace a07;
#define CHECK(...) do { if (!(__VA_ARGS__)) throw std::runtime_error(#__VA_ARGS__); } while (false)
template<class F> void rejects(F f) {
    bool caught=false; try { f(); } catch(const std::invalid_argument&) { caught=true; }
    CHECK(caught);
}
void neighbors_symmetric() {
    for(bool odd:{false,true}) {
        Grid g(7,8,odd);
        for(int i=0;i<56;++i) {
            Cell a=g.cell(i); CHECK(g.index(a)==i); CHECK(g.distance(a,a)==0);
            auto ns=g.neighbors(a); CHECK(ns.size()>=2 && ns.size()<=6);
            for(Cell b:ns) { CHECK(g.distance(a,b)==1); auto back=g.neighbors(b); CHECK(std::find(back.begin(),back.end(),a)!=back.end()); }
            for(int j=0;j<56;++j) CHECK(g.distance(a,g.cell(j))==g.distance(g.cell(j),a));
        }
        CHECK(g.distance({0,0},{6,0})==6);
        CHECK(g.distance({2,2},{2,3})==1);
        CHECK(g.distance({2,2},{1,3})==(odd?1:2));
        CHECK(g.neighbors({3,3}).size()==6);
    }
}
void no_occupied_step() {
    Board b(Grid(7,8,true),{{1,0,{0,2},1},{2,0,{1,2},1},{3,1,{3,2},1}});
    auto d=b.plan(1,{},{}); CHECK(d.kind==Kind::move && d.target==3 && d.step.has_value());
    CHECK(*d.step!=Cell{1,2}); CHECK(b.grid().distance({0,2},*d.step)==1);
    CHECK(!b.begin(1,{1,2},0,10));
}
void unreachable_wait() {
    Board b(Grid(3,1,true),{{1,0,{0,0},1},{2,0,{1,0},1},{3,1,{2,0},1}});
    auto d=b.plan(1,{},{}); CHECK(d.kind==Kind::wait && d.target==3 && !d.step);
}
void mirror_without_ties() {
    Board a(Grid(7,8,true),{{1,0,{1,2},1},{2,1,{3,2},1}});
    Board b(Grid(7,8,true),{{99,1,{5,5},1},{42,0,{3,5},1}});
    auto x=a.plan(1,{},{}), y=b.plan(99,{},{});
    CHECK(x.target==2 && y.target==42 && x.step==Cell{2,2} && y.step==Cell{4,5});
}
void equal_distance_tie_mode() {
    Board b(Grid(7,8,true),{{1,0,{3,2},1},{9,1,{2,2},1},{2,1,{4,2},1}});
    CHECK(b.plan(1,{},{}).target==2);
    Policy p; p.tie=Tie::cell; CHECK(b.plan(1,{},p).target==9);
}
void swap_collision() {
    Board b(Grid(5,1,true),{{1,0,{0,0},1},{2,1,{2,0},1}});
    auto t=b.begin(1,{1,0},0,10); CHECK(t);
    CHECK(!b.begin(2,{1,0},0,10)); CHECK(!b.begin(2,{0,0},0,10));
    CHECK(b.finish(*t,10)); CHECK(!b.begin(1,{2,0},10,10)); CHECK(!b.begin(2,{1,0},10,10));
}
void dead_unit_releases_cell() {
    Board b(Grid(5,1,true),{{1,0,{0,0},1},{2,1,{2,0},1}});
    auto t=b.begin(1,{1,0},0,10); CHECK(t); CHECK(b.kill(1,1)); CHECK(!b.finish(*t,10));
    auto u=b.begin(2,{1,0},10,10); CHECK(u); CHECK(b.finish(*u,20));
    CHECK(b.begin(2,{0,0},20,10));
}
void path_order() {
    Board b(Grid(7,8,true),{{1,0,{1,2},1},{2,1,{2,3},1}});
    CHECK(b.plan(1,{},{}).step==Cell{2,2});
    Policy p; p.reverse_path=true; CHECK(b.plan(1,{},p).step==Cell{1,3});
}
void aggro_retarget() {
    Board b(Grid(7,8,true),{{1,0,{1,2},1},{2,1,{2,2},1},{3,1,{5,2},1}});
    Policy p; p.retain=true;
    CHECK(b.plan(1,3,p).target==3); CHECK(b.plan(1,3,{}).target==2);
    CHECK(b.set_targetable(3,false,0)); CHECK(b.plan(1,3,p).target==2);
    CHECK(b.kill(2,1)); CHECK(b.plan(1,2,p).kind==Kind::no_target);
    CHECK(b.set_targetable(3,true,2)); CHECK(b.plan(1,2,p).target==3);
}
void timing_stale_ticket() {
    Board b(Grid(5,1,true),{{1,0,{0,0},1},{2,1,{4,0},1}});
    auto t=b.begin(1,{1,0},5,10); CHECK(t && t->due==15);
    CHECK(b.plan(1,{},{}).kind==Kind::moving);
    CHECK(!b.finish(*t,14)); CHECK(b.position(1)==Cell{0,0});
    CHECK(b.finish(*t,15)); CHECK(b.position(1)==Cell{1,0});
    auto u=b.begin(1,{2,0},15,10); CHECK(u); CHECK(!b.finish(*t,25));
    CHECK(b.finish(*u,25)); CHECK(b.position(1)==Cell{2,0});
}
void invalid_input() {
    rejects([]{Grid g(0,8,true);}); rejects([]{Grid g(17,1,true);});
    Grid g(7,8,true); rejects([&]{g.distance({-1,0},{0,0});});
    rejects([&]{Board b(g,{{1,0,{0,0},1},{1,1,{1,0},1}});});
    rejects([&]{Board b(g,{{1,0,{0,0},1},{2,1,{0,0},1}});});
    rejects([&]{Board b(g,{{1,0,{0,0},0}});});
    Board b(g,{{1,0,{0,0},1},{2,1,{3,0},1}});
    rejects([&]{b.begin(1,{1,0},0,0);});
    rejects([&]{b.begin(1,{1,0},std::numeric_limits<Time>::max(),1);});
    CHECK(b.trace().empty()); CHECK(b.position(1)==Cell{0,0});
    CHECK(b.begin(1,{1,0},1,2)); rejects([&]{b.kill(2,0);});
}
void deterministic_trace() {
    auto run=[](bool reverse){
        std::vector<Unit> u={{1,0,{0,0},1},{2,1,{4,0},1}};
        if(reverse)std::reverse(u.begin(),u.end());
        Board b(Grid(5,1,true),u); auto t=b.begin(1,{1,0},0,10); CHECK(t);
        CHECK(b.finish(*t,10)); CHECK(b.kill(2,11)); return b.trace();
    };
    auto a=run(false); CHECK(a==run(true));
    CHECK(a=="0\treserve\t1\t0,0\t1,0\n10\tarrive\t1\t0,0\t1,0\n11\tdeath\t2\t4,0\t4,0\n");
}
void reservation_blocks_path() {
    Board b(Grid(4,3,true),{{1,0,{0,0},1},{2,0,{1,1},1},{3,1,{3,0},1}});
    CHECK(b.begin(2,{1,0},0,10));
    auto d=b.plan(1,{},{}); CHECK(d.kind==Kind::move && d.step==Cell{0,1});
}
void decision_trace() {
    Board b(Grid(4,1,true),{{1,0,{0,0},1},{2,1,{3,0},1}});
    auto d=b.plan(1,{},{}); CHECK(decision_line(0,1,d)=="0\tmove\t1\t2\t1,0\n");
    auto t=b.begin(1,*d.step,0,10); CHECK(t && b.finish(*t,10));
    d=b.plan(1,{},{}); t=b.begin(1,*d.step,10,10); CHECK(t && b.finish(*t,20));
    d=b.plan(1,{},{}); CHECK(d.kind==Kind::attack && !d.step);
    CHECK(decision_line(20,1,d)=="20\tattack\t1\t2\t-\n");
    CHECK(b.kill(2,21)); CHECK(decision_line(21,1,b.plan(1,{},{}))=="21\tno_target\t1\t-\t-\n");
}
int main(int argc,char**argv) {
    if(argc!=2)return 2;
    const std::pair<std::string,void(*)()> tests[]={
        {"neighbors_symmetric",neighbors_symmetric},{"no_occupied_step",no_occupied_step},{"unreachable_wait",unreachable_wait},{"mirror_without_ties",mirror_without_ties},{"equal_distance_tie_mode",equal_distance_tie_mode},{"swap_collision",swap_collision},{"dead_unit_releases_cell",dead_unit_releases_cell},{"path_order",path_order},{"aggro_retarget",aggro_retarget},{"timing_stale_ticket",timing_stale_ticket},{"invalid_input",invalid_input},{"deterministic_trace",deterministic_trace},{"reservation_blocks_path",reservation_blocks_path},{"decision_trace",decision_trace}};
    for(auto [name,fn]:tests)if(name==argv[1]){try{fn();return 0;}catch(const std::exception&e){std::cerr<<name<<": "<<e.what()<<'\n';return 1;}}
    return 2;
}
