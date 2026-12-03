#include <algorithm>
#include <array>
#include <charconv>
#include <chrono>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <limits>
#include <queue>
#include <stdexcept>
#include <string>
#include <vector>
using i64 = std::int64_t;
using u64 = std::uint64_t;
constexpr int W=7,H=8,N=W*H;
struct Unit {
    int id,team,col,row; i64 hp,shield,ad,armor,mr,range,period,windup,move,crit,crit_mult,mana,mana_cap,mana_attack,mana_hit,spell,spell_delay;
    bool alive() const { return hp>0; }
    int cell() const { return row*W+col; }
};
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
struct Result { int winner; i64 end_ms,events; u64 digest; };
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
i64 number(const std::string& s){i64 n=0;auto r=std::from_chars(s.data(),s.data()+s.size(),n);if(r.ec!=std::errc()||r.ptr!=s.data()+s.size())throw std::runtime_error("bad integer: "+s);return n;}
std::vector<Unit> load(const std::string& path){
    std::ifstream in(path);if(!in)throw std::runtime_error("cannot open scenario");std::vector<Unit> v;std::string line;std::array<bool,N> occupied{};
    const std::string header="id\tteam\tcol\trow\thp_m\tshield_m\tad_m\tarmor\tmr\trange\tperiod_ms\twindup_ms\tmove_ms\tcrit_bp\tcrit_mult_bp\tmana_m\tmana_cap_m\tmana_attack_m\tmana_hit_m\tspell_m\tspell_delay_ms";
    if(!std::getline(in,line))throw std::runtime_error("missing header");
    if(!line.empty()&&line.back()=='\r')line.pop_back();
    if(line!=header)throw std::runtime_error("invalid scenario header");
    while(std::getline(in,line)){if(!line.empty()&&line.back()=='\r')line.pop_back();if(line.empty()||line[0]=='#')continue;std::vector<i64> x;std::size_t pos=0;for(;;){auto end=line.find('\t',pos);x.push_back(number(line.substr(pos,end==std::string::npos?end:end-pos)));if(end==std::string::npos)break;pos=end+1;}
        if(x.size()!=21)throw std::runtime_error("expected 21 columns");
        for(auto n:x)if(n<-10000||n>1000000000)throw std::runtime_error("stat out of bounds");
        for(int i=0;i<21;++i)if(i!=7&&i!=8&&x[i]<0)throw std::runtime_error("negative stat");
        if(x[0]>1000000||x[1]>1||x[2]>=W||x[3]>=H||x[4]<1||x[7]>10000||x[8]>10000||x[9]<1||x[9]>14||x[10]<1||x[11]>=x[10]||x[12]<1||x[13]>10000||x[14]<10000||x[14]>100000||x[15]>x[16]||x[20]>60000)throw std::runtime_error("invalid stat or coordinate");
        int cell=int(x[3])*W+int(x[2]);if(occupied[cell])throw std::runtime_error("duplicate cell");occupied[cell]=true;
        v.push_back({int(x[0]),int(x[1]),int(x[2]),int(x[3]),x[4],x[5],x[6],x[7],x[8],x[9],x[10],x[11],x[12],x[13],x[14],x[15],x[16],x[17],x[18],x[19],x[20]});
    }
    std::sort(v.begin(),v.end(),[](auto& a,auto& b){return a.id<b.id;});for(std::size_t i=1;i<v.size();++i)if(v[i].id==v[i-1].id)throw std::runtime_error("duplicate id");
    if(std::none_of(v.begin(),v.end(),[](auto& x){return x.team==0;})||std::none_of(v.begin(),v.end(),[](auto& x){return x.team==1;}))throw std::runtime_error("both teams required");
    return v;
}
int main(int argc,char** argv){try{
    if(argc<2||argc>5){std::cerr<<"usage: combat SCENARIO.tsv [seed=1] [max_ms=30000] [runs=1]\n";return 2;}
    auto units=load(argv[1]);i64 seed=argc>2?number(argv[2]):1,limit=argc>3?number(argv[3]):30000,runs=argc>4?number(argv[4]):1;
    if(seed<0||limit<1||limit>600000||runs<1||runs>10000000)throw std::runtime_error("invalid arguments");
    auto start=std::chrono::steady_clock::now();u64 digest=0; i64 wins[3]={},events=0;Result last{};
    for(i64 i=0;i<runs;++i){Engine e(units,u64(seed)+u64(i),limit,runs==1?&std::cout:nullptr);last=e.run();++wins[last.winner+1];events+=last.events;digest^=last.digest+u64(i);}
    double sec=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
    std::cerr<<"{\"runs\":"<<runs<<",\"draws\":"<<wins[0]<<",\"team0\":"<<wins[1]<<",\"team1\":"<<wins[2]<<",\"events\":"<<events<<",\"last_end_ms\":"<<last.end_ms<<",\"digest\":"<<digest<<",\"seconds\":"<<sec<<",\"runs_per_second\":"<<runs/std::max(sec,1e-9)<<"}\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 2;}}
