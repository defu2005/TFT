#include "core/legacy.hpp"
#include <algorithm>
#include <chrono>
#include <iostream>
#include <stdexcept>
using namespace tft::legacy;

int main(int argc,char** argv){try{
    if(argc<2||argc>5){std::cerr<<"usage: combat SCENARIO.tsv [seed=1] [max_ms=30000] [runs=1]\n";return 2;}
    auto units=load(argv[1]);i64 seed=argc>2?number(argv[2]):1,limit=argc>3?number(argv[3]):30000,runs=argc>4?number(argv[4]):1;
    if(seed<0||limit<1||limit>600000||runs<1||runs>10000000)throw std::runtime_error("invalid arguments");
    auto start=std::chrono::steady_clock::now();u64 digest=0; i64 wins[3]={},events=0;Result last{};
    for(i64 i=0;i<runs;++i){last=run(units,u64(seed)+u64(i),limit,runs==1?&std::cout:nullptr);++wins[last.winner+1];events+=last.events;digest^=last.digest+u64(i);}
    double sec=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
    std::cerr<<"{\"runs\":"<<runs<<",\"draws\":"<<wins[0]<<",\"team0\":"<<wins[1]<<",\"team1\":"<<wins[2]<<",\"events\":"<<events<<",\"last_end_ms\":"<<last.end_ms<<",\"digest\":"<<digest<<",\"seconds\":"<<sec<<",\"runs_per_second\":"<<runs/std::max(sec,1e-9)<<"}\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 2;}}
