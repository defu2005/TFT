#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <optional>
#include <vector>

namespace a17 {
using Id = std::uint32_t;
using Count = std::uint32_t;
using Gold = std::uint32_t;
using Seed = std::uint64_t;
constexpr std::size_t players = 8, slots = 5, tiers = 5;
using Offer = std::optional<Id>;
using Shop = std::array<Offer, slots>;
using Odds = std::array<std::uint32_t, tiers>;
struct Champion { Id id; std::uint8_t tier; Count copies; Gold price; bool operator==(const Champion&) const = default; };
struct Config {
    std::vector<Champion> roster;
    std::map<unsigned, Odds> odds_bp;
    Gold roll_price;
    bool operator==(const Config&) const = default;
};
struct Start { unsigned level; Gold gold; Count capacity; bool operator==(const Start&) const = default; };
// Only this value type may cross the mock policy boundary; not Pool itself.
struct View {
    bool alive, locked;
    unsigned level;
    Gold gold;
    Count capacity;
    std::uint64_t revision;
    Shop shop;
    std::map<Id, Count> owned;
    bool operator==(const View&) const = default;
};
struct Ledger { std::uint64_t available, reserved, owned, total; bool operator==(const Ledger&) const = default; };
enum class Error { ok, invalid_player, eliminated, locked, insufficient_gold, stale_offer, invalid_slot, empty_slot, capacity, unknown_champion, invalid_count, insufficient_owned, overflow, unknown_level };
enum class Kind { refresh, reroll, lock, unlock, buy, sell, eliminate, set_level };
// One externally delimited logical tick per batch; sequence unique within player.
struct Action {
    std::size_t player;
    std::uint64_t sequence;
    Kind kind;
    std::size_t slot = 0;
    std::uint64_t revision = 0;
    Id id = 0;
    Count count = 1;
    unsigned level = 0;
};
struct Outcome { std::size_t player; std::uint64_t sequence; Error error; bool operator==(const Outcome&) const = default; };
class Pool {
public:
    Pool(Config config, std::array<Start, players> starts, Seed seed);
    View observe(std::size_t player) const;
    Error apply(const Action& action);
    std::vector<Outcome> apply_batch(std::vector<Action> actions);
    // Trusted simulator/auditor only. Never pass to a policy.
    Ledger audit(Id id) const;
    bool conserved() const;
    bool operator==(const Pool&) const = default;
private:
    struct Player {
        bool alive = true, locked = false;
        Start resources{};
        std::uint64_t revision = 0, rng = 0;
        Shop shop{};
        std::vector<Count> owned;
        bool operator==(const Player&) const = default;
    };
    Config config_;
    std::array<Player, players> p_{};
    std::vector<Count> available_;
    std::size_t index(Id id) const;
    void release(Player& p);
    void draw(Player& p);
};
}
