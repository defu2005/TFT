#include "core/legacy.hpp"
#include <algorithm>
#include <array>
#include <ostream>
#include <queue>
#include <stdexcept>

namespace tft::legacy {
namespace {
struct Event { i64 ms; u64 seq; int actor,target; int kind; }; // 0 ready, 1 attack impact, 2 spell impact
struct Later { bool operator()(const Event& a,const Event& b) const { return a.ms!=b.ms?a.ms>b.ms:a.seq>b.seq; } };
struct Rng { u64 s; u64 next(){ u64 z=(s+=0x9e3779b97f4a7c15ULL); z=(z^(z>>30))*0xbf58476d1ce4e5b9ULL; z=(z^(z>>27))*0x94d049bb133111ebULL; return z^(z>>31); }
    u64 bounded(u64 n){const u64 threshold=(0ULL-n)%n; u64 r; do{r=next();}while(r<threshold); return r%n;} };
constexpr int abs_i(int x){return x<0?-x:x;}
constexpr int hex_dist(int a,int b){ auto q=[](int c){return c%W-((c/W)-(c/W%2))/2;}; int dq=q(a)-q(b),dr=a/W-b/W; return (abs_i(dq)+abs_i(dr)+abs_i(dq+dr))/2; }
struct Grid {
    std::array<std::array<int,N>,N> distances{};
    std::array<std::array<int,6>,N> neighbors{};
    std::array<int,N> count{};
    constexpr Grid(){for(int c=0;c<N;++c)for(int n=0;n<N;++n){distances[c][n]=hex_dist(c,n);if(distances[c][n]==1)neighbors[c][count[c]++]=n;}}
};
constexpr Grid grid{};
int dist(int a,int b){return grid.distances[a][b];}
// All health, damage and mana are integer milli-units. Resistances are integer points.
// Candidate arithmetic, not a verified Riot rule. Round half up for positive damage.
i64 mitigated(i64 raw,i64 res){ i64 num=res>=0?100:100-2*res,den=res>=0?100+res:100-res; return (raw*num+den/2)/den; }
struct Engine {
    std::vector<Unit> u; Rng rng; i64 limit; std::ostream* trace; u64 seq=0; i64 processed=0; u64 digest=14695981039346656037ULL;
    std::priority_queue<Event,std::vector<Event>,Later> q;
    Engine(std::vector<Unit> units,u64 seed,i64 max_ms,std::ostream* out):u(std::move(units)),rng{seed},limit(max_ms),trace(out){}
    void push(i64 t,int a,int b,int k){q.push({t,seq++,a,b,k});}
    void log(i64 t,const char* kind,int a,int b,i64 raw=0,i64 damage=0,i64 absorbed=0,i64 before=0,i64 after=0,int crit=0){
        if(!trace)return;
        *trace<<t<<'\t'<<kind<<'\t'<<u[a].id<<'\t'<<(b<0?-1:u[b].id)<<'\t'<<raw<<'\t'<<damage<<'\t'<<absorbed<<'\t'<<before<<'\t'<<after<<'\t'<<u[a].mana<<'\t'<<crit<<'\t'<<u[a].col<<'\t'<<u[a].row<<'\n';
    }
    int target(int a) const { int best=-1; for(int i=0;i<int(u.size());++i) if(u[i].alive()&&u[i].team!=u[a].team){if(best<0||dist(u[a].cell(),u[i].cell())<dist(u[a].cell(),u[best].cell())||(dist(u[a].cell(),u[i].cell())==dist(u[a].cell(),u[best].cell())&&u[i].id<u[best].id))best=i;}return best; }
    int step(int a,int b) const {
        std::array<int,N> first; first.fill(-1); std::array<bool,N> blocked{}; for(const auto& x:u)if(x.alive()&&x.id!=u[a].id)blocked[x.cell()]=true;
        const int start=u[a].cell(); std::array<int,N> queue{}; int head=0,tail=0; queue[tail++]=start; first[start]=start;
        while(head<tail){ int c=queue[head++]; if(c!=start&&dist(c,u[b].cell())<=u[a].range)return first[c];
            for(int j=0;j<grid.count[c];++j){int n=grid.neighbors[c][j];if(!blocked[n]&&first[n]<0){first[n]=c==start?n:first[c];queue[tail++]=n;}}
        }return -1;
    }
    void gain(Unit& x,i64 amount){if(x.mana_cap>0)x.mana=std::min(x.mana_cap,x.mana+amount);}
    int winner() const {bool a=false,b=false;for(const auto& x:u)if(x.alive()){if(x.team==0)a=true;else b=true;}return a&&b?-1:a?0:b?1:-1;}
    Result run(){
        if(trace)*trace<<"ms\tkind\tactor\ttarget\traw_mhp\tdamage_mhp\tshield_mhp\thp_before_mhp\thp_after_mhp\tactor_mana_m\tcritical\tcol\trow\n";
        for(int a=0;a<int(u.size());++a)push(0,a,-1,0);
        i64 now=0;
        while(!q.empty()&&winner()<0&&q.top().ms<=limit){
            auto e=q.top();q.pop();now=e.ms;if(++processed>2000000)throw std::runtime_error("event budget exceeded");
            Unit& a=u[e.actor]; if(!a.alive())continue;
            if(e.kind==0){int b=target(e.actor);if(b<0)break;
                if(dist(a.cell(),u[b].cell())>a.range){int n=step(e.actor,b);if(n>=0){a.col=n%W;a.row=n/W;log(now,"move",e.actor,b);}else log(now,"wait",e.actor,b);push(now+a.move,e.actor,-1,0);continue;}
                bool cast=a.mana_cap>0&&a.mana>=a.mana_cap&&a.spell>0;
                if(cast){a.mana=0;log(now,"cast",e.actor,b);push(now+a.spell_delay,e.actor,b,2);push(now+a.spell_delay+a.period,e.actor,-1,0);}
                else {log(now,"attack_start",e.actor,b);push(now+a.windup,e.actor,b,1);push(now+a.period,e.actor,-1,0);}continue;
            }
            Unit& b=u[e.target];if(!b.alive()){log(now,"cancel",e.actor,e.target);continue;}
            bool crit=e.kind==1&&a.crit>0&&rng.bounded(10000)<u64(a.crit);
            i64 raw=e.kind==2?a.spell:a.ad; if(crit)raw=(raw*a.crit_mult+5000)/10000;
            i64 dmg=mitigated(raw,e.kind==2?b.mr:b.armor); i64 before=b.hp; i64 absorbed=std::min(b.shield,dmg); b.shield-=absorbed; b.hp=std::max<i64>(0,b.hp-(dmg-absorbed));
            if(e.kind==1)gain(a,a.mana_attack);
            if(b.alive())gain(b,b.mana_hit);
            log(now,e.kind==2?"spell_hit":"attack_hit",e.actor,e.target,raw,dmg,absorbed,before,b.hp,crit);
            if(!b.alive())log(now,"death",e.target,e.actor);
        }
        int w=winner();if(w<0)now=limit;
        for(const auto& x:u){for(i64 v:{i64(x.id),x.hp,x.shield,x.mana,i64(x.cell())}){digest^=u64(v);digest*=1099511628211ULL;}}
        return {w,now,processed,digest};
    }
};
}

Result run(const Scenario& scenario, u64 seed, i64 max_ms, std::ostream* trace) {
    if (max_ms < 1 || max_ms > 600000 || scenario.units().empty()) throw std::runtime_error("invalid arguments");
    Engine engine(scenario.units(), seed, max_ms, trace);
    return engine.run();
}
}
