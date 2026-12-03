#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <variant>
#include <vector>

namespace a16 {
using Amount = std::int64_t;
using Id = std::uint64_t;
struct Item {
    Id id = 0;
    int kind = 0;
    bool operator==(const Item&) const = default;
};
struct Unit {
    Id id = 0;
    int champion = 0;
    int star = 0;
    std::vector<Item> items;
    bool operator==(const Unit&) const = default;
};
struct UnitRule {
    std::optional<Amount> buy_price;
    std::array<std::optional<Amount>, 3> sell_price;
};
struct ItemRule {
    bool equippable = false;
    // nullopt = unrestricted; empty vector = no eligible champion.
    std::optional<std::vector<int>> allowed_champions;
};
struct Bonus {
    Amount threshold = 0;
    Amount gold = 0;
};
struct Config {
    std::string version;
    Amount interest_step = 0;
    Amount interest_cap = 0;
    Amount base_income = 0;
    Amount win_gold = 0;
    std::vector<Bonus> win_streak, loss_streak;
    Amount xp_price = 0, xp_per_purchase = 0;
    std::vector<Amount> xp_to_next;
    std::vector<std::size_t> board_caps;
    std::size_t bench_cap = 0, inventory_cap = 0, item_cap = 0;
    bool allow_unequip = false;
    std::map<int, UnitRule> champions;
    std::map<int, ItemRule> items;
};
struct State {
    Amount gold = 0;
    Amount xp = 0;
    std::size_t level = 1;
    Amount streak = 0;
    Amount interest_cap_bonus = 0;
    Id next_unit_id = 1;
    std::vector<Unit> bench, board;
    std::vector<Item> inventory;
    bool operator==(const State&) const = default;
};
enum class Outcome { win, loss, reset };
enum class Zone { bench, board };
struct Income { Outcome outcome; };
// Buy only after an external shop has validated the offer; no shared pool access.
struct Buy { int champion; };
struct Sell { Id unit; };
struct BuyXp { Amount bundles; };
struct Move { Id unit; Zone destination; };
struct Equip { Id item, unit; };
struct Unequip { Id item, unit; };
using Action = std::variant<Income, Buy, Sell, BuyXp, Move, Equip, Unequip>;
enum class Error { none, invalid_config, invalid_state, invalid_action, unknown_rule,
                   insufficient_gold, capacity, not_found, illegal_item, overflow, xp_limit };
struct Receipt {
    Amount gold_delta = 0;
    Amount interest = 0;
    Amount streak_bonus = 0;
    bool operator==(const Receipt&) const = default;
};
struct Result {
    Error error;
    std::optional<Receipt> receipt;
    bool ok() const { return error == Error::none; }
    bool operator==(const Result&) const = default;
};
bool valid_config(const Config& config);
bool valid_state(const Config& config, const State& state);
Result transact(const Config& config, State& state, const Action& action);
} // namespace a16
