#include "a09/timing.hpp"
#include <algorithm>
#include <iostream>
#include <initializer_list>
#include <utility>
#include <limits>
#include <stdexcept>
#include <string_view>
#include <vector>
using namespace tft::a09;
static Config fixture(){return {1000,200,0,100,300,0,20000,10000,true,Speed::snapshot_cycle,Death::cancel_airborne,Gain::on_hit,"synthetic hand-derived A09 candidate"};}
static void check(bool ok,const char* why){if(!ok)throw std::runtime_error(why);}
static std::vector<Ms> times(const Timing& t,Kind k){std::vector<Ms> out;for(auto e:t.trace())if(e.kind==k)out.push_back(e.ms);return out;}
static void expect(const Timing& t,Kind k,std::initializer_list<Ms> v){check(times(t,k)==std::vector<Ms>(v),name(k));}
template<class F> static void rejects(F f){try{f();}catch(const std::invalid_argument&){return;}throw std::runtime_error("invalid input accepted");}
static void period_1000_windup_200(){auto c=fixture();c.cast_enabled=false;Timing t(c);t.advance(1200);expect(t,Kind::attack_start,{0,1000});expect(t,Kind::attack_launch,{200,1200});expect(t,Kind::attack_hit,{200,1200});}
static void mana_cap(){auto c=fixture();c.initial=19000;Timing t(c);t.receive_mana(1,9000);check(t.mana()==20000,"mana cap exceeded/not reached");t.advance(1000);expect(t,Kind::cast_start,{1000});check(t.mana()==0,"cast did not spend mana");}
static void mana_lock(){auto c=fixture();c.initial=20000;Timing t(c);t.receive_mana(50,8000);t.receive_mana(399,8000);check(t.mana()==0,"mana leaked during lock");t.receive_mana(400,8000);check(t.mana()==8000,"lock endpoint must be exclusive");expect(t,Kind::mana_blocked,{50,399});expect(t,Kind::spell_hit,{100});}
static void projectile_source_death_modes(){auto c=fixture();c.travel=300;for(auto mode:{Death::cancel_airborne,Death::persist_airborne}){c.death=mode;Timing t(c);t.kill_source(250);t.advance(1500);expect(t,Kind::attack_launch,{200});if(mode==Death::persist_airborne)expect(t,Kind::attack_hit,{500});else{expect(t,Kind::attack_hit,{});expect(t,Kind::cancel_projectile,{500});}check(t.mana()==0,"dead source credited mana");expect(t,Kind::attack_start,{0});}}
static void interrupt_cancels_stale_cast(){auto c=fixture();c.initial=20000;c.cast_delay=500;Timing t(c);t.interrupt(100);t.advance(1300);expect(t,Kind::cast_start,{0});expect(t,Kind::cancel_cast,{100});expect(t,Kind::spell_hit,{});expect(t,Kind::attack_start,{1100});expect(t,Kind::attack_hit,{1300});}
static void speed_change_policy(){auto c=fixture();c.cast_enabled=false;Timing a(c);a.set_period(400,500);a.advance(2000);expect(a,Kind::attack_start,{0,1000,1500,2000});c.speed=Speed::rescale_cooldown;Timing b(c);b.set_period(400,500);b.advance(1200);expect(b,Kind::attack_start,{0,700,1200});expect(b,Kind::attack_hit,{200,900});Timing d(c);d.set_period(100,250);d.advance(600);expect(d,Kind::attack_start,{0,325,575});expect(d,Kind::attack_hit,{200,525});}
static void nonnegative_time(){Timing t(fixture());rejects([&]{t.advance(-1);});t.advance(50);rejects([&]{t.advance(49);});rejects([&]{t.receive_mana(60,-1);});check(t.now()==50,"invalid command advanced time");for(auto e:t.trace())check(e.ms>=0,"negative trace time");}
static void ranged_travel(){auto c=fixture();c.travel=1500;c.cast_enabled=false;Timing t(c);t.advance(2700);expect(t,Kind::attack_launch,{200,1200,2200});expect(t,Kind::attack_hit,{1700,2700});std::vector<Action> ids;for(auto e:t.trace())if(e.kind==Kind::attack_hit)ids.push_back(e.action);check(ids==std::vector<Action>{1,2},"overlapping projectile IDs");}
static void target_death(){auto c=fixture();c.travel=300;c.death=Death::persist_airborne;Timing a(c);a.kill_target(250);a.advance(1500);expect(a,Kind::attack_hit,{});expect(a,Kind::cancel_target,{500});Timing b(c);b.kill_target(100);b.advance(1500);expect(b,Kind::attack_launch,{});expect(b,Kind::cancel_target,{200});Timing d(c);d.kill_source(100);d.advance(1500);expect(d,Kind::cancel_windup,{100});expect(d,Kind::attack_launch,{});}
static void windup_interrupt(){Timing t(fixture());t.interrupt(100);t.advance(1400);expect(t,Kind::cancel_windup,{100});expect(t,Kind::attack_hit,{1300});expect(t,Kind::attack_start,{0,1100});auto c=fixture();c.travel=300;Timing p(c);p.interrupt(250);p.advance(500);expect(p,Kind::attack_hit,{500});}
static void mana_gain_modes(){auto c=fixture();c.travel=300;Timing h(c);h.advance(200);check(h.mana()==0,"on-hit credited early");h.advance(500);check(h.mana()==10000,"on-hit not credited");c.gain=Gain::on_launch;Timing l(c);l.advance(200);check(l.mana()==10000,"on-launch not credited");l.advance(500);check(l.mana()==10000,"double credit");}
static void cast_recovery(){auto c=fixture();c.initial=20000;c.cast_delay=500;c.speed=Speed::rescale_cooldown;Timing t(c);t.set_period(100,500);t.advance(1200);expect(t,Kind::spell_hit,{500});expect(t,Kind::attack_start,{1000});expect(t,Kind::attack_hit,{1200});}
static void determinism(){auto c=fixture();c.travel=250;Timing a(c),b(c);for(auto* t:{&a,&b}){t->receive_mana(20,9000);t->set_period(350,600);t->interrupt(1100);t->advance(3000);}check(!a.trace().empty()&&a.trace()==b.trace(),"trace not deterministic");for(std::size_t i=1;i<a.trace().size();++i)check(a.trace()[i-1].ms<=a.trace()[i].ms,"trace time reversal");}
static void boundary_invalid(){auto c=fixture();c.provenance="";rejects([&]{Timing t(c);});c=fixture();c.period=0;rejects([&]{Timing t(c);});c=fixture();c.windup=c.period;rejects([&]{Timing t(c);});c=fixture();c.travel=-1;rejects([&]{Timing t(c);});c=fixture();c.initial=c.cap+1;rejects([&]{Timing t(c);});Timing t(fixture());rejects([&]{t.set_period(5,200);});rejects([&]{t.advance(std::numeric_limits<Ms>::max());});check(t.now()==0,"rejected inputs changed time");}
static void overflow_gain(){auto c=fixture();c.cap=std::numeric_limits<Mana>::max();c.initial=c.cap-5;c.attack_gain=c.cap;Timing t(c);t.receive_mana(1,c.cap);check(t.mana()==c.cap,"overflow or saturation failure");}
static void interrupted_lock(){auto c=fixture();c.initial=20000;c.cast_delay=500;Timing t(c);t.interrupt(100);t.receive_mana(799,9000);check(t.mana()==0,"interrupted cast lock ended too early");t.receive_mana(800,9000);check(t.mana()==9000,"interrupted cast lock did not expire");expect(t,Kind::spell_hit,{});}
static void same_time_order(){auto c=fixture();c.cast_enabled=false;Timing t(c);t.kill_target(200);t.advance(1200);expect(t,Kind::attack_hit,{200});expect(t,Kind::attack_start,{0});check(t.mana()==10000,"internal event must precede equal-time input in local mode");}
static void zero_delays(){auto c=fixture();c.windup=0;c.cast_delay=0;c.mana_lock=0;c.initial=20000;Timing t(c);t.advance(1000);expect(t,Kind::spell_hit,{0});expect(t,Kind::attack_start,{1000});expect(t,Kind::attack_hit,{1000});check(t.mana()==10000,"zero-delay cycle failed");}
static void trace_fields(){auto c=fixture();c.initial=20000;Timing t(c);t.advance(100);check(t.trace()==std::vector<Trace>{{0,Kind::cast_start,1,20000,0},{100,Kind::spell_hit,1,0,0}},"cast trace identity or mana transition");}
int main(int argc,char** argv){const std::pair<std::string_view,void(*)()> cases[]={
#define CASE(x) {#x,x}
CASE(period_1000_windup_200),CASE(mana_cap),CASE(mana_lock),CASE(projectile_source_death_modes),CASE(interrupt_cancels_stale_cast),CASE(speed_change_policy),CASE(nonnegative_time),CASE(ranged_travel),CASE(target_death),CASE(windup_interrupt),CASE(mana_gain_modes),CASE(cast_recovery),CASE(determinism),CASE(boundary_invalid),CASE(overflow_gain),CASE(interrupted_lock),CASE(same_time_order),CASE(zero_delays),CASE(trace_fields)
#undef CASE
};if(argc!=2)return 2;for(auto [n,f]:cases)if(n==argv[1]){try{f();return 0;}catch(const std::exception& e){std::cerr<<n<<": "<<e.what()<<'\n';return 1;}}return 2;}
