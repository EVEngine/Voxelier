# EVEngine resolves third-party relative to CMAKE_SOURCE_DIR. Run in script
# mode from the engine checkout, before the parent includes Jolt.cmake.
cmake_minimum_required(VERSION 3.24)
include("${CMAKE_SOURCE_DIR}/cmake/third_party_pin.cmake")
include("${CMAKE_SOURCE_DIR}/cmake/third_party_build.cmake")
ensure_third_party_checkout()
