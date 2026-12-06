cmake_minimum_required(VERSION 3.20)
project(tft_mod_a10 LANGUAGES CXX)

if(NOT TARGET native_core)
  add_library(native_core STATIC
    ${CMAKE_CURRENT_SOURCE_DIR}/../../core/contracts.cpp
    ${CMAKE_CURRENT_SOURCE_DIR}/../../integration/registry.cpp
  )
  target_include_directories(native_core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/../..)
  target_compile_features(native_core PUBLIC cxx_std_20)
endif()

add_library(tft_mod_a10 STATIC src/a10_effects.cpp)
target_include_directories(tft_mod_a10 PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_link_libraries(tft_mod_a10 PUBLIC native_core)
target_compile_features(tft_mod_a10 PUBLIC cxx_std_20)

if(MSVC)
  target_compile_options(tft_mod_a10 PRIVATE /W4 /WX)
else()
  target_compile_options(tft_mod_a10 PRIVATE -Wall -Wextra -Wpedantic -Werror)
endif()

if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
  enable_testing()
  add_executable(test_a10 tests/test_a10.cpp)
  target_link_libraries(test_a10 PRIVATE tft_mod_a10)
  target_compile_features(test_a10 PRIVATE cxx_std_20)
  if(MSVC)
    target_compile_options(test_a10 PRIVATE /W4 /WX)
  else()
    target_compile_options(test_a10 PRIVATE -Wall -Wextra -Wpedantic -Werror)
  endif()
  add_test(NAME test_a10 COMMAND test_a10)
endif()
