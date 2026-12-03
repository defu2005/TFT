#include "a09/timing.hpp"
#include <algorithm>
#include <stdexcept>
#include <utility>
namespace tft::a09 {
namespace {
constexpr Ms horizon=600000;
void require(bool ok,const char* why){if(!ok)throw std::invalid_argument(why);}
void duration(Ms t){require(t>=0&&t<=horizon,"duration outside [0,600000]");}
}
bool Timing::Later::operator()(const Event& a,const Event& b) const {
    return a.at!=b.at?a.at>b.at:a.seq>b.seq;
}
Timing::Timing(Config c):cfg_(std::move(c)),mana_(cfg_.initial){
    duration(cfg_.period);duration(cfg_.windup);duration(cfg_.travel);
    duration(cfg_.cast_delay);duration(cfg_.mana_lock);
    require(cfg_.period>cfg_.windup,"period must exceed windup");
    require(cfg_.cap>=0&&mana_>=0&&mana_<=cfg_.cap&&cfg_.attack_gain>=0,"invalid mana");
    require(!cfg_.cast_enabled||cfg_.cap>0,"cast needs positive mana cap");
    require(!cfg_.provenance.empty(),"missing config provenance");
    require(cfg_.speed==Speed::snapshot_cycle||cfg_.speed==Speed::rescale_cooldown,"invalid speed mode");
    require(cfg_.death==Death::cancel_airborne||cfg_.death==Death::persist_airborne,"invalid death mode");
    require(cfg_.gain==Gain::on_launch||cfg_.gain==Gain::on_hit,"invalid gain mode");
    ready(0);
}
void Timing::schedule(Ms at,EventKind kind,Action token){
    if(at<now_)throw std::logic_error("event in past");
    events_.push({at,++seq_,kind,token});
}
void Timing::ready(Ms at){
    ready_at_=at;ready_pending_=true;schedule(at,EventKind::ready,++ready_token_);
}
void Timing::record(Kind kind,Action action){trace_.push_back({now_,kind,action,mana_,mana_});}
void Timing::gain(Mana amount,Action action){
    const auto before=mana_;
    const bool blocked=!source_alive_||now_<lock_until_;
    if(!blocked)mana_+=std::min(amount,cfg_.cap-mana_); // no overflowing addition
    trace_.push_back({now_,blocked?Kind::mana_blocked:Kind::mana_gain,action,before,mana_});
}
void Timing::dispatch(Event e){
    switch(e.kind){
    case EventKind::ready:
        if(e.token!=ready_token_||!ready_pending_)return;
        ready_pending_=false;
        if(!source_alive_||!target_alive_)return;
        if(phase_!=Phase::idle)throw std::logic_error("ready while busy");
        active_=++action_;
        if(cfg_.cast_enabled&&mana_==cfg_.cap&&now_>=lock_until_){
            phase_=Phase::casting;
            trace_.push_back({now_,Kind::cast_start,active_,mana_,0});
            mana_=0;lock_until_=now_+cfg_.cast_delay+cfg_.mana_lock;
            schedule(now_+cfg_.cast_delay,EventKind::spell,active_);
        }else{
            phase_=Phase::windup;launch_at_=now_+cfg_.windup;
            record(Kind::attack_start,active_);
            schedule(launch_at_,EventKind::launch,active_);
            ready(now_+cfg_.period);
        }
        break;
    case EventKind::launch:
        if(phase_!=Phase::windup||e.token!=active_)return;
        phase_=Phase::idle;active_=0;
        if(!target_alive_){record(Kind::cancel_target,e.token);return;}
        record(Kind::attack_launch,e.token);
        if(cfg_.gain==Gain::on_launch)gain(cfg_.attack_gain,e.token);
        schedule(now_+cfg_.travel,EventKind::impact,e.token);
        break;
    case EventKind::impact:
        if(!target_alive_){record(Kind::cancel_target,e.token);return;}
        if(!source_alive_&&cfg_.death==Death::cancel_airborne){record(Kind::cancel_projectile,e.token);return;}
        record(Kind::attack_hit,e.token);
        if(source_alive_&&cfg_.gain==Gain::on_hit)gain(cfg_.attack_gain,e.token);
        break;
    case EventKind::spell:
        if(phase_!=Phase::casting||e.token!=active_)return;
        phase_=Phase::idle;active_=0;
        record(target_alive_?Kind::spell_hit:Kind::cancel_target,e.token);
        if(source_alive_&&target_alive_)ready(now_+cfg_.period);
        break;
    }
}
void Timing::advance(Ms to){
    require(to>=now_&&to<=horizon,"time outside monotone horizon");
    while(!events_.empty()&&events_.top().at<=to){
        const auto e=events_.top();events_.pop();now_=e.at;dispatch(e);
    }
    now_=to;
}
void Timing::receive_mana(Ms at,Mana amount){
    require(amount>=0,"negative mana gain");advance(at);gain(amount,0);
}
void Timing::set_period(Ms at,Ms period){
    duration(period);require(period>cfg_.windup,"period must exceed windup");advance(at);
    const auto old=cfg_.period;cfg_.period=period;record(Kind::speed_change);
    if(cfg_.speed==Speed::rescale_cooldown&&ready_pending_&&old!=period){
        // Remaining <= old period. Durations bounded so multiplication fits int64.
        const Ms remaining=ready_at_-now_;
        const Ms scaled=(remaining*period+old-1)/old;
        const Ms next=now_+scaled;
        ready(phase_==Phase::windup?std::max(next,launch_at_):next);
    }
}
void Timing::cancel_active(){
    if(phase_==Phase::idle)return;
    record(phase_==Phase::casting?Kind::cancel_cast:Kind::cancel_windup,active_);
    active_=0;phase_=Phase::idle;ready_pending_=false;++ready_token_;
}
void Timing::interrupt(Ms at){
    advance(at);
    if(phase_!=Phase::idle){cancel_active();if(source_alive_&&target_alive_)ready(now_+cfg_.period);}
}
void Timing::kill_source(Ms at){
    advance(at);if(!source_alive_)return;
    source_alive_=false;record(Kind::source_death);cancel_active();ready_pending_=false;++ready_token_;
}
void Timing::kill_target(Ms at){
    advance(at);if(!target_alive_)return;
    target_alive_=false;record(Kind::target_death);
}
const char* name(Kind k){
    switch(k){
#define K(x) case Kind::x:return #x;
    K(attack_start) K(attack_launch) K(attack_hit) K(cast_start) K(spell_hit)
    K(cancel_windup) K(cancel_cast) K(cancel_projectile) K(cancel_target)
    K(mana_gain) K(mana_blocked) K(speed_change) K(source_death) K(target_death)
#undef K
    }return "unknown";
}
}
