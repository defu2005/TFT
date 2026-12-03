#pragma once
#include "mock.hpp"

namespace a19::training {
// Explicit training-only opt-in; not part of the policy library or mask API.
struct PrivilegedCriticState {
    mock::World world;
};
inline PrivilegedCriticState for_critic(const mock::World& world) { return {world}; }
}
