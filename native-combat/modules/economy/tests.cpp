#include "economy.hpp"
#include <algorithm>
#include <iostream>
#include <limits>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
using namespace a16;
#define CHECK(e) do { if (!(e)) throw std::runtime_error(std::string(#e) + " at line " + std::to_string(__LINE__)); } while (false)
namespace {
constexpr Amount max_amount = std::numeric_limits<Amount>::max();
Config config() {
    return {"synthetic-a16-v1", 10, 5, 5, 1, {{2,1},{4,2}}, {{2,1},{4,2}},
            4, 4, {4,8}, {1,2,3}, 3, 5, 3, false,
            {{1,{1,{1,3,9}}},{2,{2,{2,5,13}}},{3,{std::nullopt,{1,std::nullopt,std::nullopt}}}},
            {{1,{true,std::nullopt}},{2,{false,std::nullopt}},{3,{true,std::vector<int>{2}}}}};
}
State start(Amount gold = 50) { State s; s.gold=gold; return s; }
Result good(const Config& c, State& s, Action a) {
    auto before=s;
    auto r=transact(c,s,a);
    CHECK(r.ok()); CHECK(r.receipt.has_value()); CHECK(valid_state(c,s));
    CHECK(r.receipt->gold_delta==s.gold-before.gold); return r;
}
void bad(const Config& c, State& s, Action a, Error e) {
    const auto before=s; auto r=transact(c,s,a);
    CHECK(r.error==e); CHECK(!r.receipt); CHECK(s==before);
}
std::map<int,int> copies(const State& s) {
    std::map<int,int> r;
    for (auto group : {&s.bench,&s.board}) for (const auto& u:*group)
        r[u.champion]+=(u.star==1?1:u.star==2?3:9);
    return r;
}
std::set<Id> items(const State& s) {
    std::set<Id> ids;
    for (const auto& i:s.inventory) CHECK(ids.insert(i.id).second);
    for(auto group:{&s.bench,&s.board}) for(const auto& u:*group)
        for(const auto& i:u.items) CHECK(ids.insert(i.id).second);
    return ids;
}
void interest_9_10_19_20_50() {
    auto c=config(); const std::array<Amount,5> g{9,10,19,20,50}, e{0,1,1,2,5};
    for(std::size_t i=0;i<g.size();++i) { auto s=start(g[i]); auto r=good(c,s,Income{Outcome::reset}); CHECK(r.receipt->interest==e[i]); CHECK(s.gold==g[i]+5+e[i]); }
}
void augmented_interest_cap() {
    auto c=config(); auto s=start(90); s.interest_cap_bonus=2;
    auto r=good(c,s,Income{Outcome::reset}); CHECK(r.receipt->interest==7); CHECK(s.gold==102);
}
void buy_insufficient_gold_atomic() { auto c=config(); auto s=start(1); s.inventory={{10,1}}; bad(c,s,Buy{2},Error::insufficient_gold); }
void combine_3_copies() {
    auto c=config(); auto s=start(); for(int i=0;i<3;++i) good(c,s,Buy{1});
    CHECK(s.gold==47); CHECK(s.bench.size()==1); CHECK(s.bench[0].star==2); CHECK(s.bench[0].id==1); CHECK(copies(s).at(1)==3); CHECK(s.next_unit_id==4);
}
void sell_returns_declared_gold() {
    auto c=config(); auto s=start(); s.bench={{1,2,2,{{11,1}}}}; s.next_unit_id=2;
    good(c,s,Sell{1}); CHECK(s.gold==55); CHECK(s.bench.empty()); CHECK((s.inventory==std::vector<Item>{{11,1}}));
}
void full_bench() {
    auto c=config(); auto s=start(); good(c,s,Buy{1}); good(c,s,Buy{1}); good(c,s,Buy{2});
    bad(c,s,Buy{2},Error::capacity); good(c,s,Buy{1}); CHECK(s.bench.size()==2); CHECK(copies(s).at(1)==3);
}
void illegal_xp() {
    auto c=config(); auto s=start(3); bad(c,s,BuyXp{-1},Error::invalid_action); bad(c,s,BuyXp{0},Error::invalid_action);
    bad(c,s,BuyXp{1},Error::insufficient_gold); s.gold=50;
    bad(c,s,BuyXp{4},Error::xp_limit); good(c,s,BuyXp{3}); CHECK(s.level==3); bad(c,s,BuyXp{1},Error::xp_limit);
}
void xp_progression() {
    auto c=config(); auto s=start(); good(c,s,BuyXp{2}); CHECK(s.level==2); CHECK(s.xp==4); CHECK(s.gold==42);
    good(c,s,BuyXp{1}); CHECK(s.level==3); CHECK(s.xp==0); CHECK(s.gold==38);
}
void streak_income() {
    auto c=config(); auto s=start(0); good(c,s,Income{Outcome::win}); CHECK(s.streak==1); CHECK(s.gold==6);
    auto r=good(c,s,Income{Outcome::win}); CHECK(s.streak==2); CHECK(r.receipt->streak_bonus==1); CHECK(s.gold==13);
    good(c,s,Income{Outcome::loss}); CHECK(s.streak==-1); r=good(c,s,Income{Outcome::loss}); CHECK(s.streak==-2); CHECK(r.receipt->streak_bonus==1);
    good(c,s,Income{Outcome::reset}); CHECK(s.streak==0);
}
void cascade_and_items() {
    auto c=config(); c.bench_cap=5; auto s=start();
    s.board={{1,1,2,{{10,1}}}}; s.bench={{2,1,2,{{11,1}}},{3,1,1,{{12,1}}},{4,1,1,{}}}; s.next_unit_id=5;
    const auto before=items(s); good(c,s,Buy{1}); CHECK(s.board.size()==1); CHECK(s.board[0].id==1); CHECK(s.board[0].star==3);
    CHECK(s.bench.empty()); CHECK(copies(s).at(1)==9); CHECK(items(s)==before);
    s=start(); s.bench={{1,1,1,{{10,1},{11,1}}},{2,1,1,{{12,1},{13,1}}}}; s.next_unit_id=3;
    bad(c,s,Buy{1},Error::capacity);
}
void item_legality() {
    auto c=config(); auto s=start(); s.inventory={{10,1},{11,2},{12,3}}; good(c,s,Buy{1});
    bad(c,s,Equip{99,1},Error::not_found); bad(c,s,Equip{11,1},Error::illegal_item); bad(c,s,Equip{12,1},Error::illegal_item);
    good(c,s,Equip{10,1}); CHECK(s.bench[0].items.size()==1); bad(c,s,Equip{10,1},Error::not_found);
    bad(c,s,Unequip{10,1},Error::illegal_item); c.allow_unequip=true; good(c,s,Unequip{10,1}); CHECK(s.inventory.size()==3);
    good(c,s,Equip{10,1}); c.inventory_cap=2; bad(c,s,Sell{1},Error::capacity);
    c.inventory_cap=5; c.item_cap=1; s.inventory.push_back({13,1}); bad(c,s,Equip{13,1},Error::capacity);
}
void invalid_config_state() {
    auto c=config(); auto s=start(); c.interest_step=0; bad(c,s,Income{Outcome::win},Error::invalid_config);
    c=config(); c.xp_to_next[0]=0; bad(c,s,BuyXp{1},Error::invalid_config); c=config(); c.win_streak={{3,1},{2,2}};
    bad(c,s,Income{Outcome::win},Error::invalid_config); c=config(); s.gold=-1; bad(c,s,Buy{1},Error::invalid_state);
    s=start(); s.inventory={{1,1},{1,1}}; bad(c,s,Buy{1},Error::invalid_state);
    s=start(); s.bench={{1,1,1,{}},{2,1,1,{}},{3,1,1,{}}}; s.next_unit_id=4; bad(c,s,Buy{1},Error::invalid_state);
    s=start(); bad(c,s,Income{static_cast<Outcome>(99)},Error::invalid_action); bad(c,s,Move{1,static_cast<Zone>(99)},Error::invalid_action);
}
void unknown_rules() {
    auto c=config(); auto s=start(); bad(c,s,Buy{999},Error::unknown_rule); bad(c,s,Buy{3},Error::unknown_rule);
    s.bench={{1,3,2,{}}}; s.next_unit_id=2; bad(c,s,Sell{1},Error::unknown_rule);
    s=start(); s.inventory={{1,999}}; bad(c,s,Buy{1},Error::invalid_state);
}
void overflow() {
    auto c=config(); auto s=start(max_amount); bad(c,s,Income{Outcome::win},Error::overflow);
    s.bench={{1,1,1,{}}}; s.next_unit_id=2; bad(c,s,Sell{1},Error::overflow);
    s=start(); s.interest_cap_bonus=max_amount; bad(c,s,Income{Outcome::reset},Error::overflow);
    s=start(); s.streak=max_amount; bad(c,s,Income{Outcome::win},Error::overflow);
    s=start(); s.next_unit_id=std::numeric_limits<Id>::max(); bad(c,s,Buy{1},Error::overflow);
    s=start(max_amount); bad(c,s,BuyXp{max_amount},Error::overflow);
}
void board_cap() {
    auto c=config(); auto s=start(); good(c,s,Buy{1}); good(c,s,Buy{2}); good(c,s,Move{1,Zone::board});
    bad(c,s,Move{2,Zone::board},Error::capacity); good(c,s,BuyXp{1}); good(c,s,Move{2,Zone::board}); CHECK(s.board.size()==2);
    bad(c,s,Move{2,Zone::board},Error::invalid_action); bad(c,s,Sell{99},Error::not_found);
}
void replay_conservation() {
    auto c=config(); c.allow_unequip=true; auto a=start(200); a.inventory={{10,1},{11,1},{12,3}}; auto b=a;
    const auto original_items=items(a); std::uint32_t rng=0xA1600011u;
    for(int n=0;n<5000;++n) {
        rng=rng*1664525u+1013904223u; auto which=(rng>>16)%8u;
        rng=rng*1664525u+1013904223u; Id id=static_cast<Id>((rng>>16)%32u)+1;
        Action action=Buy{1};
        switch(which) {
            case 0: action=Buy{1}; break; case 1: action=Buy{2}; break;
            case 2: action=Sell{id}; break; case 3: action=Move{id,Zone::board}; break;
            case 4: action=Move{id,Zone::bench}; break; case 5: action=Equip{10+(id%3),id}; break;
            case 6: action=Unequip{10+(id%3),id}; break; case 7: action=BuyXp{1}; break;
        }
        auto before=a; auto expected=copies(a); auto ra=transact(c,a,action), rb=transact(c,b,action);
        CHECK(ra==rb); CHECK(a==b); CHECK(valid_state(c,a)); CHECK(items(a)==original_items);
        if(!ra.ok()) { CHECK(a==before); CHECK(!ra.receipt); continue; }
        CHECK(ra.receipt && ra.receipt->gold_delta==a.gold-before.gold);
        if(auto buy=std::get_if<Buy>(&action)) { ++expected[buy->champion]; CHECK(a.gold-before.gold==-*c.champions.at(buy->champion).buy_price); }
        if(auto sell=std::get_if<Sell>(&action)) {
            bool found=false; for(auto group:{&before.bench,&before.board}) for(const auto& u:*group) if(u.id==sell->unit) {
                expected[u.champion]-=(u.star==1?1:u.star==2?3:9); CHECK(a.gold-before.gold==*c.champions.at(u.champion).sell_price[static_cast<std::size_t>(u.star-1)]); found=true;
            } CHECK(found);
        }
        if(std::holds_alternative<BuyXp>(action)) CHECK(a.gold-before.gold==-c.xp_price);
        if(std::holds_alternative<Move>(action)||std::holds_alternative<Equip>(action)||std::holds_alternative<Unequip>(action)) CHECK(a.gold==before.gold);
        for(auto it=expected.begin();it!=expected.end();) if(it->second==0) it=expected.erase(it); else ++it;
        CHECK(copies(a)==expected);
    }
}
} // namespace
int main(int argc,char** argv) {
    const std::map<std::string,void(*)()> tests={
#define TEST(n) {#n,n}
        TEST(interest_9_10_19_20_50),TEST(augmented_interest_cap),TEST(buy_insufficient_gold_atomic),TEST(combine_3_copies),
        TEST(sell_returns_declared_gold),TEST(full_bench),TEST(illegal_xp),TEST(xp_progression),TEST(streak_income),TEST(cascade_and_items),
        TEST(item_legality),TEST(invalid_config_state),TEST(unknown_rules),TEST(overflow),TEST(board_cap),TEST(replay_conservation)
#undef TEST
    };
    try { if(argc!=2) return 2; tests.at(argv[1])(); return 0; }
    catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}
