cmake_minimum_required(VERSION 3.20)
project(tft_native_combat LANGUAGES CXX)

option(TFT_WARNINGS_AS_ERRORS "Treat compiler warnings as errors" OFF)
option(TFT_ENABLE_TESTING "Enable CTest registration for Order-0 contract tests" ON)

# Only A00-owned files are in the root build. Worker modules (A06-A15) remain isolated until Gate G1 passes.
add_library(native_core STATIC core/legacy.cpp core/scenario.cpp core/contracts.cpp integration/registry.cpp)
target_include_directories(native_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_features(native_core PUBLIC cxx_std_20)
add_executable(combat src/main.cpp)
target_link_libraries(combat PRIVATE native_core)
add_executable(contract_tests integration/tests/contract_tests.cpp)
target_link_libraries(contract_tests PRIVATE native_core)
foreach(target native_core combat contract_tests)
  if(MSVC)
    target_compile_options(${target} PRIVATE /W4 $<$<BOOL:${TFT_WARNINGS_AS_ERRORS}>:/WX>)
  else()
    target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic $<$<BOOL:${TFT_WARNINGS_AS_ERRORS}>:-Werror>)
  endif()
endforeach()

if(TFT_ENABLE_TESTING)
  enable_testing()
  foreach(test_name IN ITEMS
      test_v01_duel
      test_v01_seed
      test_contract_invalid_version
      test_damage_balance
      test_combat_input
      test_outcome
      test_observation
      test_trace_event
      test_lobby
      test_registry
      test_invalid_limit)
    add_test(
      NAME ${test_name}
      COMMAND contract_tests ${test_name} "${CMAKE_CURRENT_SOURCE_DIR}/fixtures"
      WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    )
  endforeach()
endif()
