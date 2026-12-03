#include "tft_damage/damage.hpp"
#include <array>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string_view>
using namespace tft::damage;

#define CHECK(expr) do { if (!(expr)) throw std::runtime_error(#expr); } while (false)

template<class F> void invalid(F f) {
    try { f(); } catch (const std::invalid_argument&) { return; }
    throw std::runtime_error("expected invalid_argument");
}
Hit basic(Kind kind, Amount raw) { return {kind, raw, false, 14000, 10000, 0}; }
void test_100_ad_100_armor_20_shield() {
    const std::array<Amount,1> s{20000};
    auto r=resolve(basic(Kind::physical,100000),{70000,70000,100,0},s);
    CHECK(r.raw_mhp==100000 && r.mitigated_mhp==50000);
    CHECK(r.absorbed_mhp==20000 && r.hp_loss_mhp==30000);
    CHECK(r.hp_before_mhp==70000 && r.hp_after_mhp==40000 && r.hp_delta_mhp==-30000);
    CHECK(r.displayed_candidate_hp==50 && r.overkill_mhp==0);
}
void test_minus100_armor() {
    CHECK(resolve(basic(Kind::physical,100000),{200000,200000,-100,0},{}).mitigated_mhp==150000);
}
void test_true_damage_resistance() {
    auto r=resolve({Kind::true_damage,100000,false,14000,12000,2500},{200000,200000,500,-100},{});
    CHECK(r.after_resistance_mhp==120000 && r.mitigated_mhp==90000);
}
void test_overkill_clamped() {
    const std::array<Amount,1> s{10000};
    auto r=resolve(basic(Kind::physical,100000),{30000,80000,0,0},s);
    CHECK(r.hp_after_mhp==0 && r.hp_loss_mhp==30000 && r.overkill_mhp==60000);
    CHECK(r.absorbed_mhp==10000 && r.displayed_candidate_hp==100);
}
void test_multiple_shields_order() {
    std::array<Amount,4> s{10000,0,20000,30000};
    auto r=resolve(basic(Kind::magic,25000),{50000,50000,0,0},s);
    CHECK(r.shields.size()==4);
    CHECK((r.shields[0]==ShieldDelta{10000,10000,0}));
    CHECK((r.shields[1]==ShieldDelta{0,0,0}));
    CHECK((r.shields[2]==ShieldDelta{20000,15000,5000}));
    CHECK((r.shields[3]==ShieldDelta{30000,0,30000}));
    CHECK(r.hp_loss_mhp==0 && r.absorbed_mhp==25000);
    CHECK((s==std::array<Amount,4>{10000,0,20000,30000}));
}
void test_extreme_input_rejects_overflow() {
    invalid([]{resolve({Kind::physical,std::numeric_limits<Amount>::max(),true,100000,100000,0},{1,1,-10000,0},{});});
    invalid([]{resolve(basic(Kind::physical,1),{1,1,std::numeric_limits<Amount>::min(),0},{});});
    invalid([]{heal({std::numeric_limits<Amount>::max(),100000,0},{1,1,0,0});});
}
void test_magic_resistance() {
    CHECK(resolve(basic(Kind::magic,90000),{100000,100000,1000,50},{}).mitigated_mhp==60000);
    CHECK(resolve(basic(Kind::magic,100000),{200000,200000,1000,-100},{}).mitigated_mhp==150000);
}
void test_crit_and_raw() {
    const Target t{200000,200000,100,0};
    auto r=resolve({Kind::physical,100000,true,14000,10000,0},t,{});
    CHECK(r.raw_mhp==100000 && r.after_crit_mhp==140000 && r.mitigated_mhp==70000);
    CHECK(resolve(basic(Kind::physical,100000),t,{}).after_crit_mhp==100000);
}
void test_amp_reduction_order() {
    // 1 * 1.5 -> 2, then armor 100 -> 1, then 50% reduction -> 1.
    auto r=resolve({Kind::physical,1,false,14000,15000,5000},{10,10,100,0},{});
    CHECK(r.after_amp_mhp==2 && r.after_resistance_mhp==1 && r.mitigated_mhp==1);
    auto big=resolve({Kind::physical,100000,true,15000,12000,2500},{200000,200000,50,0},{});
    CHECK(big.after_crit_mhp==150000 && big.after_amp_mhp==180000);
    CHECK(big.after_resistance_mhp==120000 && big.mitigated_mhp==90000);
}
void test_round_half_up() {
    const Target t{10000,10000,100,0};
    CHECK(resolve(basic(Kind::physical,1),t,{}).mitigated_mhp==1);
    CHECK(resolve(basic(Kind::true_damage,499),t,{}).displayed_candidate_hp==0);
    CHECK(resolve(basic(Kind::true_damage,500),t,{}).displayed_candidate_hp==1);
}
void test_zero_and_full_reduction() {
    const std::array<Amount,1> s{10000}; const Target t{10000,10000,0,0};
    auto r=resolve({Kind::true_damage,100000,true,14000,10000,10000},t,s);
    CHECK(r.mitigated_mhp==0 && r.hp_after_mhp==10000 && r.shields[0].after_mhp==10000);
    CHECK(resolve(basic(Kind::physical,0),t,s).hp_loss_mhp==0);
}
void test_healing_overheal() {
    auto r=heal({50000,10000,0},{70000,100000,0,0});
    CHECK(r.raw_mhp==50000 && r.effective_mhp==50000);
    CHECK(r.hp_delta_mhp==30000 && r.overheal_mhp==20000 && r.hp_after_mhp==100000);
    CHECK(heal({0,10000,0},{100000,100000,0,0}).overheal_mhp==0);
}
void test_healing_modifiers() {
    auto r=heal({100000,15000,2000},{10000,200000,0,0});
    CHECK(r.after_amp_mhp==150000 && r.effective_mhp==120000 && r.hp_after_mhp==130000);
}
void test_no_revive() {
    invalid([]{heal({10000,10000,0},{0,100000,0,0});});
    invalid([]{resolve(basic(Kind::physical,10000),{0,100000,0,0},{});});
}
void test_invalid_inputs() {
    const Target t{100,100,0,0};
    invalid([&]{resolve(basic(Kind::physical,-1),t,{});});
    invalid([&]{resolve(basic(static_cast<Kind>(99),1),t,{});});
    invalid([&]{resolve({Kind::physical,1,false,9999,10000,0},t,{});});
    invalid([&]{resolve({Kind::physical,1,false,14000,-1,0},t,{});});
    invalid([&]{resolve({Kind::physical,1,false,14000,10000,10001},t,{});});
    invalid([&]{resolve(basic(Kind::magic,1),{100,99,0,0},{});});
    invalid([&]{resolve(basic(Kind::magic,1),{100,100,0,10001},{});});
    invalid([&]{const std::array<Amount,2> s{100,-1};resolve(basic(Kind::physical,1),t,s);});
    invalid([&]{heal({1,10000,-1},t);});
}
void test_max_supported_input() {
    // 10^12 milli x 10 crit x 10 amp, negative armor -10000 = 20100/10100.
    auto r=resolve({Kind::physical,1000000000000,true,100000,100000,0},{1,1,-10000,0},{});
    CHECK(r.after_amp_mhp==100000000000000 && r.mitigated_mhp==199009900990099);
    CHECK(r.overkill_mhp==199009900990098 && r.hp_after_mhp==0);
}
void test_deterministic_conservation() {
    const std::array<Amount,3> s{1234,0,6789};
    for (auto kind : {Kind::physical,Kind::magic,Kind::true_damage})
        for (auto raw : {0,1,500,10000,100000})
            for (auto res : {-10000,-100,0,100,10000}) {
                Hit h{kind,raw,true,14000,11000,3333}; Target t{4321,10000,res,-res};
                auto r=resolve(h,t,s); CHECK(r==resolve(h,t,s));
                CHECK(r.mitigated_mhp==r.absorbed_mhp+r.hp_loss_mhp+r.overkill_mhp);
                CHECK(r.hp_after_mhp==t.hp_mhp-r.hp_loss_mhp && r.hp_after_mhp>=0);
                CHECK(r.hp_delta_mhp==-r.hp_loss_mhp && r.shields.size()==s.size());
                Amount absorbed=0;
                for (const auto& x:r.shields) { CHECK(x.before_mhp==x.absorbed_mhp+x.after_mhp && x.after_mhp>=0); absorbed+=x.absorbed_mhp; }
                CHECK(absorbed==r.absorbed_mhp);
            }
}
int main(int argc,char** argv) {
    if (argc!=2) return 2;
    try {
#define RUN(name) if (std::string_view(argv[1])==#name) {name();return 0;}
        RUN(test_100_ad_100_armor_20_shield) RUN(test_minus100_armor)
        RUN(test_true_damage_resistance) RUN(test_overkill_clamped)
        RUN(test_multiple_shields_order) RUN(test_extreme_input_rejects_overflow)
        RUN(test_magic_resistance) RUN(test_crit_and_raw) RUN(test_amp_reduction_order)
        RUN(test_round_half_up) RUN(test_zero_and_full_reduction) RUN(test_healing_overheal)
        RUN(test_healing_modifiers) RUN(test_no_revive) RUN(test_invalid_inputs)
        RUN(test_max_supported_input) RUN(test_deterministic_conservation)
#undef RUN
        return 2;
    } catch (const std::exception& e) { std::cerr<<argv[1]<<": "<<e.what()<<'\n'; return 1; }
}
