#pragma once
#include <array>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <vector>
namespace a07 {
using Time=std::int64_t;
struct Cell { int col,row; bool operator==(const Cell&) const=default; };
class Grid {
    int w_,h_; bool odd_;
    std::vector<std::vector<Cell>> neighbors_;
public:
    Grid(int width,int height,bool odd_rows_shift_right);
    int size() const {return w_*h_;}
    int index(Cell) const;
    Cell cell(int) const;
    int distance(Cell,Cell) const;
    const std::vector<Cell>& neighbors(Cell) const;
};
struct Unit { int id,team; Cell pos; int range; bool alive=true,targetable=true; };
enum class Tie { id,cell };
struct Policy { Tie tie=Tie::id; bool retain=false,reverse_path=false; };
enum class Kind { no_target,wait,attack,move,moving };
struct Decision { Kind kind; std::optional<int> target; std::optional<Cell> step; };
std::string decision_line(Time now,int actor,const Decision&);
struct Ticket { int id; Cell from,to; Time due; std::uint64_t serial; bool operator==(const Ticket&) const=default; };
class Board {
    Grid g_; std::map<int,Unit> units_; std::map<int,Ticket> moving_;
    std::vector<int> occupied_,reserved_; Time clock_=0; std::uint64_t serial_=0; std::string trace_;
    void check_time(Time) const;
    void log(Time,const char*,int,Cell,Cell);
    const Unit& unit(int) const;
    bool free(Cell) const;
public:
    Board(Grid,std::vector<Unit>);
    const Grid& grid() const {return g_;}
    Cell position(int id) const;
    Decision plan(int id,std::optional<int> previous,Policy) const;
    std::optional<Ticket> begin(int id,Cell to,Time now,Time duration);
    bool finish(const Ticket&,Time now);
    bool kill(int id,Time now);
    bool set_targetable(int id,bool,Time now);
    const std::string& trace() const {return trace_;}
};
}
