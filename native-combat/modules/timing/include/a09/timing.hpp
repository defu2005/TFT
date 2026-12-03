#pragma once
#include <cstdint>
#include <queue>
#include <string>
#include <vector>
namespace tft::a09 {
using Ms = std::int64_t;
using Mana = std::int64_t;
using Action = std::uint64_t;
enum class Speed { snapshot_cycle, rescale_cooldown };
enum class Death { cancel_airborne, persist_airborne };
enum class Gain { on_launch, on_hit };
enum class Kind { attack_start, attack_launch, attack_hit, cast_start, spell_hit,
                  cancel_windup, cancel_cast, cancel_projectile, cancel_target,
                  mana_gain, mana_blocked, speed_change, source_death, target_death };
struct Config {
    Ms period, windup, travel, cast_delay, mana_lock;
    Mana initial, cap, attack_gain;
    bool cast_enabled;
    Speed speed;
    Death death;
    Gain gain;
    std::string provenance;
};
struct Trace {
    Ms ms;
    Kind kind;
    Action action;
    Mana before, after;
    bool operator==(const Trace&) const = default;
};
class Timing {
public:
    explicit Timing(Config config);
    void advance(Ms to);
    void receive_mana(Ms at, Mana amount);
    void set_period(Ms at, Ms period);
    void interrupt(Ms at);
    void kill_source(Ms at);
    void kill_target(Ms at);
    Mana mana() const { return mana_; }
    Ms now() const { return now_; }
    const std::vector<Trace>& trace() const { return trace_; }
private:
    enum class Phase { idle, windup, casting };
    enum class EventKind { ready, launch, impact, spell };
    struct Event { Ms at; Action seq; EventKind kind; Action token; };
    struct Later { bool operator()(const Event& a, const Event& b) const; };
    Config cfg_;
    Ms now_=0, ready_at_=0, launch_at_=0, lock_until_=0;
    Mana mana_=0;
    bool source_alive_=true, target_alive_=true, ready_pending_=false;
    Phase phase_=Phase::idle;
    Action seq_=0, action_=0, active_=0, ready_token_=0;
    std::priority_queue<Event,std::vector<Event>,Later> events_;
    std::vector<Trace> trace_;
    void schedule(Ms at, EventKind kind, Action token);
    void ready(Ms at);
    void record(Kind kind, Action action=0);
    void gain(Mana amount, Action action);
    void dispatch(Event event);
    void cancel_active();
};
const char* name(Kind kind);
}
