#pragma once
#include <algorithm>
#include <compare>
#include <cstdint>
#include <deque>
#include <limits>
#include <map>
#include <set>
#include <type_traits>
#include <utility>
#include <optional>
#include <stdexcept>
#include <vector>
namespace tft::effects {
using Unit=std::uint32_t; using Time=std::int64_t; using Amount=std::int64_t;
enum class Stat { ad, ap, armor, mr, attack_speed };
enum class Status { stun, silence, root, disarm };
enum class Mode { stack, refresh, replace };
enum class Apply { applied, blocked };
enum class TieOrder { ascending, descending };
enum class Expiry { exclude_last_tick, include_last_tick };
enum class Order { flat_then_percent, percent_then_flat };
enum class Immunity { suppress_existing, block_only };
enum class ActionKind { damage, heal, shield, emit };
enum class Recipient { owner, actor, target };
enum class EventKind { hit, cast, death };
enum class Role { actor, target };
struct Key { Unit target,source; std::uint32_t id; auto operator<=>(const Key&) const = default; };
struct Modifier { Stat stat; Amount flat; int bp; bool operator==(const Modifier&) const=default; };
struct Action { ActionKind kind; Recipient recipient; Amount amount; EventKind emit=EventKind::hit; bool operator==(const Action&) const=default; };
struct Periodic { Time period; Action action; bool operator==(const Periodic&) const=default; };
struct Trigger { EventKind event; Role role; Action action; bool operator==(const Trigger&) const=default; };
struct Spec { unsigned cap=1; std::optional<Modifier> mod; std::optional<Status> cc,immune; std::optional<Periodic> periodic; std::optional<Trigger> trigger; bool operator==(const Spec&) const=default; };
struct Event { EventKind kind; Unit actor,target; };
struct Intent { Time time; Key key; Unit source,recipient; ActionKind kind; Amount amount; bool operator==(const Intent&) const=default; };
struct Config { Order order=Order::flat_then_percent; Immunity immunity=Immunity::suppress_existing; unsigned max_active=4096; TieOrder tie=TieOrder::ascending; Expiry expiry=Expiry::exclude_last_tick; };
// Caller shares one budget across a causal chain, including downstream hooks.
struct Budget {
    static constexpr unsigned max_work=100000;
    unsigned remaining;
    explicit Budget(unsigned n):remaining(n) {
        if(n==0 || n>max_work) throw std::invalid_argument("invalid work budget");
    }
    void spend() {
        if(remaining>max_work) throw std::invalid_argument("invalid work budget");
        if(remaining==0) throw std::length_error("effects work budget exhausted");
        --remaining;
    }
};

// Standalone candidate module; the combat scheduler and HP state live outside it.
class Engine {
    static constexpr Amount value_limit=1000000000;
    static constexpr Amount bp_scale=10000;
    static constexpr unsigned max_stacks=64, max_instances=4096, max_units=256;
    struct Active { Spec spec; unsigned stacks; Time expires; std::optional<Time> next; };
    Config config_;
    Time now_=0;
    std::set<Unit> units_;
    std::map<Key,Active> active_;

    template<class E> static bool valid(E v,E last) {
        using I=std::underlying_type_t<E>;
        return static_cast<I>(v)>=0 && static_cast<I>(v)<=static_cast<I>(last);
    }
    static void require(bool ok,const char* message) {
        if(!ok) throw std::invalid_argument(message);
    }
    void known(Unit id) const { require(units_.contains(id),"unknown or removed unit"); }
    static Amount checked_add(Amount a,Amount b) {
        constexpr auto hi=std::numeric_limits<Amount>::max(), lo=std::numeric_limits<Amount>::min();
        if((b>0 && a>hi-b)||(b<0 && a<lo-b)) throw std::overflow_error("effect arithmetic overflow");
        return a+b;
    }
    // The second operand is nonnegative by construction.
    static Amount checked_mul(Amount a,Amount b) {
        constexpr auto hi=std::numeric_limits<Amount>::max(), lo=std::numeric_limits<Amount>::min();
        if(b==0) return 0;
        if(b<0 || a>hi/b || a<lo/b) throw std::overflow_error("effect multiplication overflow");
        return a*b;
    }
    static Amount percent(Amount base,Amount factor) {
        // Decompose before multiplying, so an identity modifier is safe even at INT64_MAX.
        return checked_add(checked_mul(base/bp_scale,factor),checked_mul(base%bp_scale,factor)/bp_scale);
    }
    static std::optional<Time> following(Time t,Time period) {
        if(t>std::numeric_limits<Time>::max()-period) return std::nullopt;
        return t+period;
    }
    static void validate(const Action& a,bool periodic) {
        require(valid(a.kind,ActionKind::emit)&&valid(a.recipient,Recipient::target)&&valid(a.emit,EventKind::death),"invalid action enum");
        require(a.kind==ActionKind::emit ? a.amount==0 : a.amount>0 && a.amount<=value_limit,"invalid action amount");
        if(periodic) require(a.kind!=ActionKind::emit && a.recipient==Recipient::owner,"periodic action must target owner and emit a numeric intent");
    }
    static void validate(const Spec& s) {
        require(s.cap>=1 && s.cap<=max_stacks,"invalid stack cap");
        require(s.mod||s.cc||s.immune||s.periodic||s.trigger,"empty effect");
        if(s.mod) require(valid(s.mod->stat,Stat::attack_speed)&&s.mod->flat>=-value_limit&&s.mod->flat<=value_limit&&s.mod->bp>=-bp_scale&&s.mod->bp<=bp_scale,"invalid modifier");
        if(s.cc) require(valid(*s.cc,Status::disarm),"invalid status");
        if(s.immune) require(valid(*s.immune,Status::disarm),"invalid immunity");
        if(s.cc && s.immune) require(*s.cc!=*s.immune,"effect cannot apply and immunize same status");
        if(s.periodic) {
            require(s.periodic->period>0,"invalid period");
            validate(s.periodic->action,true);
        }
        if(s.trigger) {
            require(valid(s.trigger->event,EventKind::death)&&valid(s.trigger->role,Role::target),"invalid trigger enum");
            validate(s.trigger->action,false);
        }
    }
    bool immunity(Unit id,Status s) const {
        for(const auto& [key,a]:active_) if(key.target==id && a.spec.immune==s) return true;
        return false;
    }
    static Intent intent(Time t,Key k,const Active& a,const Action& action,Unit recipient) {
        return {t,k,k.source,recipient,action.kind,checked_mul(action.amount,a.stacks)};
    }
public:
    explicit Engine(const std::vector<Unit>& units,Config config={}):config_(config) {
        require(units.size()>0 && units.size()<=max_units,"invalid unit count");
        require(valid(config.order,Order::percent_then_flat)&&valid(config.immunity,Immunity::block_only)&&valid(config.tie,TieOrder::descending)&&valid(config.expiry,Expiry::include_last_tick)&&config.max_active>0&&config.max_active<=max_instances,"invalid config");
        units_.insert(units.begin(),units.end());
        require(units_.size()==units.size(),"duplicate unit ID");
    }
    Apply apply(Key key,const Spec& spec,Time duration,Mode mode) {
        known(key.source); known(key.target); validate(spec);
        require(duration>0 && valid(mode,Mode::replace),"invalid lifetime or apply mode");
        const Time end=checked_add(now_,duration);
        auto it=active_.find(key);
        if(it!=active_.end() && mode!=Mode::replace)
            require(it->second.spec==spec,"stack/refresh cannot change effect definition");
        if(spec.cc && immunity(key.target,*spec.cc)) return Apply::blocked;
        if(it==active_.end() && active_.size()>=config_.max_active) throw std::length_error("effect capacity exhausted");
        if(it!=active_.end() && mode!=Mode::replace) {
            auto& a=it->second;
            if(mode==Mode::stack) a.stacks=std::min(a.stacks+1,spec.cap);
            a.expires=end;
        } else {
            const auto next=spec.periodic?following(now_,spec.periodic->period):std::nullopt;
            active_.insert_or_assign(key,Active{spec,1,end,next});
        }
        return Apply::applied;
    }
    unsigned stacks(Key key) const {
        const auto it=active_.find(key); return it==active_.end()?0:it->second.stacks;
    }
    Amount modified(Unit id,Stat stat,Amount base) const {
        known(id); require(valid(stat,Stat::attack_speed),"invalid stat");
        Amount flat=0,bp=0;
        for(const auto& [key,a]:active_) {
            if(key.target!=id||!a.spec.mod||a.spec.mod->stat!=stat) continue;
            flat=checked_add(flat,checked_mul(a.spec.mod->flat,a.stacks));
            bp=checked_add(bp,checked_mul(a.spec.mod->bp,a.stacks));
        }
        const Amount factor=std::max<Amount>(0,checked_add(bp_scale,bp));
        return config_.order==Order::flat_then_percent ? percent(checked_add(base,flat),factor) : checked_add(percent(base,factor),flat);
    }
    bool has_status(Unit id,Status s) const {
        known(id); require(valid(s,Status::disarm),"invalid status");
        if(config_.immunity==Immunity::suppress_existing && immunity(id,s)) return false;
        for(const auto& [key,a]:active_) if(key.target==id&&a.spec.cc==s) return true;
        return false;
    }
    bool erase(Key key) {return active_.erase(key)!=0;}
    bool is_immune(Unit id,Status s) const {
        known(id); require(valid(s,Status::disarm),"invalid status");
        return immunity(id,s);
    }
    void remove_unit(Unit id) {
        known(id);
        std::erase_if(active_,[id](const auto& p){return p.first.source==id || p.first.target==id;});
        units_.erase(id);
    }
    Time now() const {return now_;}
    std::optional<Time> next_due() const {
        std::optional<Time> result;
        for(const auto& [key,a]:active_) {
            const auto t=a.next?std::min(*a.next,a.expires):a.expires;
            if(!result||t<*result) result=t;
        }
        return result;
    }
    // All intents are generated before committing state. Budget exhaustion leaves
    // the clock/effects unchanged and returns no partial output, but spends budget.
    std::vector<Intent> advance(Time to,Budget& budget) {
        require(to>=now_,"effect time cannot run backward");
        std::vector<Intent> out;
        auto staged=active_;
        for(auto it=staged.begin();it!=staged.end();) {
            const Key key=it->first;
            auto& a=it->second;
            while(a.next && *a.next<=to && (*a.next<a.expires || (*a.next==a.expires && config_.expiry==Expiry::include_last_tick))) {
                budget.spend();
                const auto& p=*a.spec.periodic;
                out.push_back(intent(*a.next,key,a,p.action,key.target));
                a.next=following(*a.next,p.period);
            }
            if(a.expires<=to) it=staged.erase(it); else ++it;
        }
        std::sort(out.begin(),out.end(),[this](const auto& a,const auto& b){
            if(a.time!=b.time) return a.time<b.time;
            return config_.tie==TieOrder::ascending ? a.key<b.key : b.key<a.key;
        });
        active_.swap(staged); now_=to;
        return out;
    }
    // FIFO cascade; root + every matched trigger consume one unit each. No
    // callback into combat code: caller resolves numerical intents and shares budget.
    std::vector<Intent> dispatch(Event event,Budget& budget) const {
        require(valid(event.kind,EventKind::death),"invalid event");
        known(event.actor); known(event.target);
        std::deque<Event> pending{event};
        std::vector<Intent> out;
        while(!pending.empty()) {
            budget.spend();
            const auto current=pending.front(); pending.pop_front();
            auto fire=[&](const auto& entry) {
                const auto& [key,a]=entry;
                if(!a.spec.trigger) return;
                const auto& t=*a.spec.trigger;
                if(t.event!=current.kind || key.target!=(t.role==Role::actor?current.actor:current.target)) return;
                budget.spend();
                const auto& action=t.action;
                const Unit recipient=action.recipient==Recipient::owner?key.target:action.recipient==Recipient::actor?current.actor:current.target;
                if(action.kind==ActionKind::emit) pending.push_back({action.emit,key.source,recipient});
                else out.push_back(intent(now_,key,a,action,recipient));
            };
            if(config_.tie==TieOrder::ascending) for(const auto& entry:active_) fire(entry);
            else for(auto it=active_.rbegin();it!=active_.rend();++it) fire(*it);
        }
        return out;
    }
};
}
