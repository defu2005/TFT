#include "core/legacy.hpp"
#include <algorithm>
#include <array>
#include <charconv>
#include <fstream>
#include <stdexcept>

namespace tft::legacy {
i64 number(const std::string& s){i64 n=0;auto r=std::from_chars(s.data(),s.data()+s.size(),n);if(r.ec!=std::errc()||r.ptr!=s.data()+s.size())throw std::runtime_error("bad integer: "+s);return n;}
Scenario load(const std::string& path){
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
    return Scenario(std::move(v));
}
}
