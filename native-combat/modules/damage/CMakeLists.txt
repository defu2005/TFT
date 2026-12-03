cmake_minimum_required(VERSION 3.20)
project(tft_damage_candidate LANGUAGES CXX)
add_library(tft_damage STATIC src/damage.cpp)
target_include_directories(tft_damage PUBLIC include)
target_compile_features(tft_damage PUBLIC cxx_std_20)
set_target_properties(tft_damage PROPERTIES CXX_EXTENSIONS OFF)
add_executable(damage_tests tests/damage_tests.cpp)
target_link_libraries(damage_tests PRIVATE tft_damage)
set_target_properties(damage_tests PROPERTIES CXX_EXTENSIONS OFF)
foreach(target tft_damage damage_tests)
  if(MSVC)
    target_compile_options(${target} PRIVATE /W4)
  else()
    target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic)
  endif()
endforeach()
enable_testing()
foreach(name
    test_100_ad_100_armor_20_shield test_minus100_armor
    test_true_damage_resistance test_overkill_clamped
    test_multiple_shields_order test_extreme_input_rejects_overflow
    test_magic_resistance test_crit_and_raw test_amp_reduction_order
    test_round_half_up test_zero_and_full_reduction test_healing_overheal
    test_healing_modifiers test_no_revive test_invalid_inputs
    test_max_supported_input test_deterministic_conservation)
  add_test(NAME ${name} COMMAND damage_tests ${name})
endforeach()
