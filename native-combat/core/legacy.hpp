#pragma once
#include <cstdint>
#include <iosfwd>
#include <string>
#include <utility>
#include <vector>

namespace tft::legacy {
using i64 = std::int64_t;
using u64 = std::uint64_t;
constexpr int W=7,H=8,N=W*H;
struct Unit {
    int id,team,col,row; i64 hp,shield,ad,armor,mr,range,period,windup,move,crit,crit_mult,mana,mana_cap,mana_attack,mana_hit,spell,spell_delay;
    bool alive() const { return hp>0; }
    int cell() const { return row*W+col; }
};
struct Result { int winner; i64 end_ms,events; u64 digest; };

// Created only by the validated V0.1 loader; no mutable unit access.
class Scenario {
    std::vector<Unit> units_;
    explicit Scenario(std::vector<Unit> units): units_(std::move(units)) {}
    friend Scenario load(const std::string&);
public:
    const std::vector<Unit>& units() const noexcept { return units_; }
};
i64 number(const std::string& text);
Scenario load(const std::string& path);
// winner == -1 retains V0.1 unresolved timeout/draw semantics.
Result run(const Scenario& scenario, u64 seed, i64 max_ms, std::ostream* trace=nullptr);
}
