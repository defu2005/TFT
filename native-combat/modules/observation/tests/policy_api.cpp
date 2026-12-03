#include "policy.hpp"
#include <type_traits>
using namespace a19;
template<class T> concept HasSeed=requires(T t) { t.seed; };
template<class T> concept HasShop=requires(T t) { t.shop; };
template<class T> concept HasTruePool=requires(T t) { t.true_pool; };
template<class T> concept HasFuture=requires(T t) { t.future_matches; };
static_assert(!HasSeed<Observation> && !HasTruePool<Observation> && !HasFuture<Observation>);
static_assert(!HasShop<Opponent> && !HasShop<Formation> && HasShop<Own>);
static_assert(std::is_same_v<decltype(&legal_mask),ActionMask(*)(const Observation&)>);
int main() {
    Observation o;
    o.phase=Phase::finished;
    return legal_mask(o)==ActionMask{} ? 0 : 1;
}
