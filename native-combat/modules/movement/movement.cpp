#include "movement.hpp"
#include <algorithm>
#include <cstdlib>
#include <limits>
#include <stdexcept>
#include <tuple>
#include <utility>
namespace a07 {
Grid::Grid(int w,int h,bool odd):w_(w),h_(h),odd_(odd) {
    if(w<1||w>16||h<1||h>16) throw std::invalid_argument("grid dimensions");
    neighbors_.resize(size());
    for(int a=0;a<size();++a) for(int b=0;b<size();++b)
        if(distance(cell(a),cell(b))==1) neighbors_[a].push_back(cell(b));
}
int Grid::index(Cell p) const {
    if(p.col<0||p.col>=w_||p.row<0||p.row>=h_) throw std::invalid_argument("cell outside grid");
    return p.row*w_+p.col;
}
Cell Grid::cell(int i) const {
    if(i<0||i>=size()) throw std::invalid_argument("cell index");
    return {i%w_,i/w_};
}
int Grid::distance(Cell a,Cell b) const {
    index(a); index(b);
    auto q=[&](Cell p){return p.col-(p.row+(odd_?-1:1)*(p.row%2))/2;};
    int dq=q(a)-q(b),dr=a.row-b.row;
    return (std::abs(dq)+std::abs(dr)+std::abs(dq+dr))/2;
}
const std::vector<Cell>& Grid::neighbors(Cell p) const{return neighbors_[index(p)];}
Board::Board(Grid g,std::vector<Unit> u):g_(std::move(g)),occupied_(g_.size(),-1),reserved_(g_.size(),-1) {
    for(auto x:u) {
        int i=g_.index(x.pos);
        if(x.id<0||x.team<0||x.team>1||x.range<1||x.range>32||units_.contains(x.id)) throw std::invalid_argument("unit attributes");
        if(x.alive&&occupied_[i]!=-1) throw std::invalid_argument("duplicate live cell");
        units_.emplace(x.id,x);
        if(x.alive)occupied_[i]=x.id;
    }
}
const Unit& Board::unit(int id) const {
    auto it=units_.find(id); if(it==units_.end())throw std::invalid_argument("unknown unit"); return it->second;
}
Cell Board::position(int id) const{return unit(id).pos;}
bool Board::free(Cell p) const{int i=g_.index(p);return occupied_[i]==-1&&reserved_[i]==-1;}
Decision Board::plan(int id,std::optional<int> previous,Policy p) const {
    const Unit& a=unit(id);
    if(!a.alive)return {Kind::no_target,{},{}};
    if(moving_.contains(id))return {Kind::moving,{},{}};
    auto eligible=[&](const Unit& b){return b.alive&&b.targetable&&a.team!=b.team;};
    const Unit* target=nullptr;
    if(p.retain&&previous){auto it=units_.find(*previous);if(it!=units_.end()&&eligible(it->second))target=&it->second;}
    auto key=[&](const Unit& b){return std::tuple{g_.distance(a.pos,b.pos),p.tie==Tie::id?b.id:g_.index(b.pos),b.id};};
    if(!target)for(const auto& [uid,b]:units_)if(eligible(b)&&(!target||key(b)<key(*target)))target=&b;
    if(!target)return {Kind::no_target,{},{}};
    if(g_.distance(a.pos,target->pos)<=a.range)return {Kind::attack,target->id,{}};
    std::array<int,256> first,queue; first.fill(-1);
    int head=0,tail=0,start=g_.index(a.pos); first[start]=start;queue[tail++]=start;
    while(head<tail) {
        int at=queue[head++]; Cell c=g_.cell(at);
        if(at!=start&&g_.distance(c,target->pos)<=a.range)return {Kind::move,target->id,g_.cell(first[at])};
        const auto& ns=g_.neighbors(c);
        for(std::size_t i=0;i<ns.size();++i) {
            Cell next=ns[p.reverse_path?ns.size()-1-i:i]; int j=g_.index(next);
            if(first[j]!=-1||!free(next))continue;
            first[j]=at==start?j:first[at]; queue[tail++]=j;
        }
    }
    return {Kind::wait,target->id,{}};
}
std::string decision_line(Time now,int actor,const Decision& d) {
    const char* kind;
    switch(d.kind) {
        case Kind::no_target: kind="no_target"; break;
        case Kind::wait: kind="wait"; break;
        case Kind::attack: kind="attack"; break;
        case Kind::move: kind="move"; break;
        case Kind::moving: kind="moving"; break;
        default: throw std::invalid_argument("decision kind");
    }
    return std::to_string(now)+"\t"+kind+"\t"+std::to_string(actor)+"\t"+(d.target?std::to_string(*d.target):"-")+"\t"+(d.step?std::to_string(d.step->col)+","+std::to_string(d.step->row):"-")+"\n";
}
void Board::check_time(Time t) const{if(t<clock_)throw std::invalid_argument("time went backwards");}
void Board::log(Time t,const char* kind,int id,Cell a,Cell b) {
    trace_+=std::to_string(t)+"\t"+kind+"\t"+std::to_string(id)+"\t"+std::to_string(a.col)+","+std::to_string(a.row)+"\t"+std::to_string(b.col)+","+std::to_string(b.row)+"\n";
}
std::optional<Ticket> Board::begin(int id,Cell to,Time now,Time duration) {
    check_time(now); const auto& a=unit(id); int j=g_.index(to);
    if(duration<=0||now>std::numeric_limits<Time>::max()-duration)throw std::invalid_argument("move duration");
    if(!a.alive||moving_.contains(id)||g_.distance(a.pos,to)!=1||!free(to))return {};
    if(serial_==std::numeric_limits<std::uint64_t>::max())throw std::invalid_argument("ticket exhaustion");
    Ticket t{id,a.pos,to,now+duration,serial_+1}; moving_.emplace(id,t); reserved_[j]=id; ++serial_; clock_=now;
    log(now,"reserve",id,t.from,t.to);return t;
}
bool Board::finish(const Ticket& t,Time now) {
    check_time(now); auto it=moving_.find(t.id);
    if(it==moving_.end()||it->second!=t||now<t.due)return false;
    auto& a=units_.at(t.id); int i=g_.index(t.from),j=g_.index(t.to);
    if(!a.alive||a.pos!=t.from||occupied_[i]!=t.id||occupied_[j]!=-1||reserved_[j]!=t.id)throw std::logic_error("broken reservation invariant");
    occupied_[i]=-1;occupied_[j]=t.id;reserved_[j]=-1;a.pos=t.to;moving_.erase(it);clock_=now;
    log(now,"arrive",t.id,t.from,t.to);return true;
}
bool Board::kill(int id,Time now) {
    check_time(now); unit(id); auto& a=units_.at(id); if(!a.alive)return false;
    auto it=moving_.find(id);
    if(it!=moving_.end()){Ticket t=it->second;reserved_[g_.index(t.to)]=-1;moving_.erase(it);log(now,"cancel",id,t.from,t.to);}
    occupied_[g_.index(a.pos)]=-1;a.alive=false;clock_=now;log(now,"death",id,a.pos,a.pos);return true;
}
bool Board::set_targetable(int id,bool value,Time now) {
    check_time(now);unit(id);auto& a=units_.at(id);if(!a.alive||a.targetable==value)return false;
    a.targetable=value;clock_=now;log(now,value?"targetable":"untargetable",id,a.pos,a.pos);return true;
}
}
