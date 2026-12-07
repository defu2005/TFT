cmake_minimum_required(VERSION 3.20)
project(tft_native_combat LANGUAGES CXX)

option(TFT_ENABLE_ORDER1 "Wire Order-1 modules (A06-A10)" OFF)
option(TFT_WARNINGS_AS_ERRORS "Treat compiler warnings as errors" OFF)
option(TFT_ENABLE_TESTING "Enable CTest registration for Order-0 contract tests" ON)

# Preserve A00 baseline DAG: native_core never depends on worker modules (A06-A10).
add_library(native_core STATIC core/legacy.cpp core/scenario.cpp core/contracts.cpp integration/registry.cpp)
target_include_directories(native_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_features(native_core PUBLIC cxx_std_20)

set(TFT_REGISTERED_MODULE_LIBS "")
set(TFT_ORDER1_MODULES a06 a07 a08 a09 a10)
if(TFT_ENABLE_ORDER1)
  foreach(mod_id IN LISTS TFT_ORDER1_MODULES)
    set(mod_cmake "${CMAKE_CURRENT_SOURCE_DIR}/modules/${mod_id}/CMakeLists.txt")
    if(NOT EXISTS "${mod_cmake}")
      message(FATAL_ERROR "Missing Order-1 module manifest: ${mod_cmake}")
    endif()
    add_subdirectory(modules/${mod_id})
    list(APPEND TFT_REGISTERED_MODULE_LIBS tft_mod_${mod_id})
  endforeach()
endif()

add_executable(combat src/main.cpp)
target_link_libraries(combat PRIVATE native_core ${TFT_REGISTERED_MODULE_LIBS})
add_executable(contract_tests integration/tests/contract_tests.cpp)
target_link_libraries(contract_tests PRIVATE native_core ${TFT_REGISTERED_MODULE_LIBS})
if(TFT_ENABLE_ORDER1)
  target_compile_definitions(combat PRIVATE TFT_HAS_ORDER1=1)
  target_compile_definitions(contract_tests PRIVATE TFT_HAS_ORDER1=1)
endif()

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
  if(TFT_ENABLE_ORDER1)
    foreach(mod_id IN LISTS TFT_ORDER1_MODULES)
      add_executable(test_${mod_id} modules/${mod_id}/tests/test_${mod_id}.cpp)
      target_link_libraries(test_${mod_id} PRIVATE tft_mod_${mod_id})
      target_compile_features(test_${mod_id} PRIVATE cxx_std_20)
      if(MSVC)
        target_compile_options(test_${mod_id} PRIVATE /W4 $<$<BOOL:${TFT_WARNINGS_AS_ERRORS}>:/WX>)
      else()
        target_compile_options(test_${mod_id} PRIVATE -Wall -Wextra -Wpedantic $<$<BOOL:${TFT_WARNINGS_AS_ERRORS}>:-Werror>)
      endif()
      add_test(NAME test_${mod_id} COMMAND test_${mod_id})
    endforeach()
  endif()
endif()
