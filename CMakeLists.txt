cmake_minimum_required(VERSION 3.24)
project(Voxelier VERSION 0.2.0 LANGUAGES CXX)
option(VOXELIER_WITH_EVENGINE "Build the EVEngine rendering and voxel modules" ON)
if(VOXELIER_WITH_EVENGINE)
    include(cmake/EVEngine.cmake)
endif()
add_subdirectory(docs EXCLUDE_FROM_ALL)
# The standalone CLI uses only Squirrel's VM and compiler. No system, IO or dynamic modules.
file(GLOB squirrel_sources CONFIGURE_DEPENDS third_party/squirrel/squirrel/*.cpp)
add_library(voxelier_squirrel STATIC ${squirrel_sources})
target_include_directories(voxelier_squirrel PUBLIC third_party/squirrel/include)
set_target_properties(voxelier_squirrel PROPERTIES CXX_STANDARD 17 CXX_STANDARD_REQUIRED YES)
add_library(voxelier_core STATIC src/model.cpp src/art.cpp src/studio.cpp src/style.cpp src/script.cpp src/vox.cpp)
target_link_libraries(voxelier_core PRIVATE voxelier_squirrel)
target_include_directories(voxelier_core PUBLIC include)
target_compile_features(voxelier_core PUBLIC cxx_std_20)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS stdlib/voxelier.nut)
file(READ stdlib/voxelier.nut NUT)
configure_file(cmake/stdlib.hpp.in "${CMAKE_CURRENT_BINARY_DIR}/stdlib.hpp" @ONLY)
target_include_directories(voxelier_core PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
add_executable(voxelier src/main.cpp src/agent.cpp src/scene.cpp src/mesh.cpp src/texture.cpp src/game.cpp src/creative.cpp src/author.cpp src/views.cpp src/animation.cpp)
target_include_directories(voxelier SYSTEM PRIVATE third_party)
target_compile_definitions(voxelier PRIVATE VOXELIER_VERSION="${PROJECT_VERSION}")
target_link_libraries(voxelier PRIVATE voxelier_core)
include(CTest)
if(BUILD_TESTING)
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    add_test(NAME world_workflow COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/world_test.py"
        "$<TARGET_FILE:voxelier>")
    add_test(NAME atlas_stream COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/stream_test.py"
        "$<TARGET_FILE:voxelier>")
    add_test(NAME structural_damage COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/structure_test.py")
    add_test(NAME scene_effects COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/effects_test.py")
    add_test(NAME gravity_placement COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/placement_test.py")
    add_test(NAME project_workflow COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/project.py"
        "$<TARGET_FILE:voxelier>")
    add_test(NAME creation_benchmark COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tools/benchmark.py"
        --voxelier "$<TARGET_FILE:voxelier>" --check)
    add_test(NAME iterative_benchmark COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tools/benchmark.py"
        --voxelier "$<TARGET_FILE:voxelier>" --check --steps 6)
    add_test(NAME multiview COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/views.py"
        "$<TARGET_FILE:voxelier>")
    add_test(NAME creative COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/creative.py"
        "$<TARGET_FILE:voxelier>" "${VOXELIER_WITH_EVENGINE}")
    add_test(NAME game_asset COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/game.py"
        "$<TARGET_FILE:voxelier>")
    add_test(NAME professional COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/pro.py"
        "$<TARGET_FILE:voxelier>" "${VOXELIER_WITH_EVENGINE}")
    add_test(NAME agent COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/agent.py"
        "$<TARGET_FILE:voxelier>" "${VOXELIER_WITH_EVENGINE}")
    add_executable(studio_tests tests/studio.cpp)
    target_link_libraries(studio_tests PRIVATE voxelier_core)
    add_test(NAME studio COMMAND studio_tests)
    add_test(NAME recipes COMMAND "${CMAKE_COMMAND}" "-Dcli=$<TARGET_FILE:voxelier>"
        "-Dexamples=${CMAKE_CURRENT_SOURCE_DIR}/examples" -P "${CMAKE_CURRENT_SOURCE_DIR}/tests/recipes.cmake")
    add_executable(model_tests tests/model.cpp)
    target_link_libraries(model_tests PRIVATE voxelier_core)
    add_test(NAME model COMMAND model_tests)
    add_test(NAME cabin COMMAND "${CMAKE_COMMAND}" "-Dcli=$<TARGET_FILE:voxelier>"
        "-Drecipe=${CMAKE_CURRENT_SOURCE_DIR}/examples/cabin.txt" -P "${CMAKE_CURRENT_SOURCE_DIR}/tests/cabin.cmake")
    add_test(NAME scene_graph COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/scene_graph.py"
        "$<TARGET_FILE:voxelier>")
endif()
if(VOXELIER_WITH_EVENGINE)
    add_library(voxelier_surface STATIC src/surface.cpp)
    if(MSVC)
        target_compile_options(voxelier_surface PRIVATE /utf-8)
    endif()
    target_include_directories(voxelier_surface PRIVATE "${engine}/src/modules")
    target_link_libraries(voxelier_surface PUBLIC voxelier_core)
    target_compile_definitions(voxelier PRIVATE VOXELIER_SURFACE)
    target_link_libraries(voxelier PRIVATE voxelier_surface)
    if(BUILD_TESTING)
        add_executable(surface_tests tests/surface.cpp)
        target_link_libraries(surface_tests PRIVATE voxelier_surface)
        add_test(NAME surface COMMAND surface_tests)
    endif()
endif()

if(VOXELIER_WITH_EVENGINE)
    # Use the engine material model and its pinned GLM and stb headers.
    add_dependencies(voxelier voxelier_engine-configure)
    target_sources(voxelier PRIVATE src/render.cpp)
    target_include_directories(voxelier PRIVATE "${engine}/src/modules"
        "${engine}/third-party/glm" "${engine}/third-party/DungeonTemplateLibrary/include"
        "${engine}/third-party/DungeonTemplateLibrary/include/DTL/ThirdParty/STB")
    if(MSVC)
        target_compile_options(voxelier PRIVATE /utf-8)
    endif()
    find_package(Vulkan QUIET COMPONENTS glslc)
    if(Vulkan_FOUND AND TARGET Vulkan::glslc)
        set(spirv "${CMAKE_CURRENT_BINARY_DIR}/voxelier_spirv.inc")
        add_custom_command(OUTPUT "${spirv}"
            COMMAND Vulkan::glslc -O --target-env=vulkan1.1 -mfmt=num
                "${CMAKE_CURRENT_SOURCE_DIR}/src/trace.comp" -o "${spirv}"
            DEPENDS src/trace.comp src/trace.inc VERBATIM)
        target_sources(voxelier PRIVATE src/gpu.cpp "${spirv}")
        target_include_directories(voxelier PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
        target_compile_definitions(voxelier PRIVATE VOXELIER_VULKAN)
        target_link_libraries(voxelier PRIVATE Vulkan::Headers ${CMAKE_DL_LIBS})
    endif()
endif()
if(BUILD_TESTING AND VOXELIER_WITH_EVENGINE)
    add_test(NAME render_cpu COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/render.py"
        "$<TARGET_FILE:voxelier>" "${CMAKE_CURRENT_SOURCE_DIR}/examples/materials.nut" cpu)
    option(VOXELIER_TEST_GPU "Require a working Vulkan 1.1 device for CTest" OFF)
    if(VOXELIER_TEST_GPU)
        add_test(NAME render_gpu COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/render.py"
            "$<TARGET_FILE:voxelier>" "${CMAKE_CURRENT_SOURCE_DIR}/examples/materials.nut" gpu)
    endif()
endif()

if(VOXELIER_WITH_EVENGINE AND Vulkan_FOUND AND TARGET Vulkan::glslc)
    set(live_modules "${engine}/src/modules")
    set(live_engine "${engine}/src/engine")
    add_executable(voxelier_live src/live.cpp src/live_mesh.cpp src/live_vk.cpp
        "${live_modules}/voxel/GreedyMesher.cpp" "${live_modules}/voxel/CubeTypeRegistry.cpp"
        "${live_engine}/common/Json.cpp" "${live_engine}/common/Status.cpp" "${live_engine}/common/Diagnostic.cpp"
        "$<$<CONFIG:Debug>:${live_engine}/common/Result.cpp>" "${live_engine}/common/Value.cpp" "${live_engine}/cmdline/Sha256.cpp")
    add_dependencies(voxelier_live voxelier_engine-configure)
    target_compile_features(voxelier_live PRIVATE cxx_std_20)
    target_compile_definitions(voxelier_live PRIVATE "$<$<NOT:$<CONFIG:Debug>>:ZEROERR_NO_ASSERT>")
    target_include_directories(voxelier_live PRIVATE third_party "${engine}/external/zeroerr/include" "${live_modules}" "${live_engine}"
        "${engine}/third-party/glm" "${CMAKE_CURRENT_BINARY_DIR}")
    add_subdirectory("${engine}/external/zeroerr/src" live_zeroerr EXCLUDE_FROM_ALL)
    target_link_libraries(voxelier_live PRIVATE Vulkan::Vulkan "$<$<CONFIG:Debug>:zeroerr>")
    if(MSVC)
        target_compile_options(voxelier_live PRIVATE /utf-8)
    endif()
    foreach(stage vert frag)
        set(shader "${CMAKE_CURRENT_BINARY_DIR}/live_${stage}.inc")
        add_custom_command(OUTPUT "${shader}" COMMAND Vulkan::glslc -O --target-env=vulkan1.1
            -mfmt=num "${CMAKE_CURRENT_SOURCE_DIR}/src/live.${stage}" -o "${shader}"
            DEPENDS "src/live.${stage}" VERBATIM)
        target_sources(voxelier_live PRIVATE "${shader}")
    endforeach()
    if(BUILD_TESTING AND VOXELIER_TEST_GPU)
        add_test(NAME live_runtime COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/live_test.py" "$<TARGET_FILE:voxelier_live>")
        set_tests_properties(live_runtime PROPERTIES TIMEOUT 60)
    endif()
endif()

if(VOXELIER_WITH_EVENGINE)
    # The EVEngine ExternalProject configures later, but Jolt is needed now.
    execute_process(
        COMMAND "${CMAKE_COMMAND}" -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/PrepareEngineDependencies.cmake"
        WORKING_DIRECTORY "${engine}"
        COMMAND_ERROR_IS_FATAL ANY)
    include("${engine}/third-party/cmake/Jolt.cmake")
    eve_add_jolt()
    add_executable(voxelier_rigid src/rigid.cpp)
    target_compile_features(voxelier_rigid PRIVATE cxx_std_20)
    target_include_directories(voxelier_rigid PRIVATE third_party)
    target_link_libraries(voxelier_rigid PRIVATE Jolt::Jolt)
    if(BUILD_TESTING)
        add_test(NAME rigid_stack COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/rigid_test.py" "$<TARGET_FILE:voxelier_rigid>")
    endif()
endif()

option(VOXELIER_WITH_JOVOX "Build native JoVox-64 CPU inference using EVEngine tensor kernels and CBLAS" OFF)
if(VOXELIER_WITH_JOVOX)
    find_package(EVEngine CONFIG REQUIRED)
    find_path(JOVOX_CBLAS_INCLUDE cblas.h REQUIRED)
    find_library(JOVOX_CBLAS_LIBRARY openblas REQUIRED)
    add_eve_plugin(voxelier_jovox SOURCES src/jovox/sample.cpp src/jovox/backbone.cpp src/jovox/dino.cpp src/vox.cpp)
    target_compile_features(voxelier_jovox PRIVATE cxx_std_20)
    target_include_directories(voxelier_jovox PRIVATE include third_party "${JOVOX_CBLAS_INCLUDE}")
    target_link_libraries(voxelier_jovox PRIVATE "${JOVOX_CBLAS_LIBRARY}")
endif()
