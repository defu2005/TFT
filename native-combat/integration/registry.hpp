#pragma once
#include "contracts/v1/types.hpp"
#include <span>
#include <string_view>

namespace tft::integration {
enum class AdapterState { legacy_only, pending_audit, ready };
struct AdapterSpec { std::string_view id,owners,input,output; AdapterState state; };
std::span<const AdapterSpec> adapters() noexcept;
const AdapterSpec* find_adapter(std::string_view id) noexcept;
// Fail closed until an accepted worker integration is committed by A00.
const AdapterSpec& require_v1_adapter(std::string_view id,contracts::v1::Version version);
}
