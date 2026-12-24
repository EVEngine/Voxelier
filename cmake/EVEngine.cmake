include(ExternalProject)
set(engine "${CMAKE_CURRENT_SOURCE_DIR}/third_party/EVEngine")
if(NOT EXISTS "${engine}/external/zeroerr/CMakeLists.txt")
    message(FATAL_ERROR "Run git submodule update --init --recursive first")
endif()

# EVEngine uses CMAKE_SOURCE_DIR for its own sources and dependency bootstrap.
# Give it a separate CMake root while controlling the module graph here.
include("${engine}/cmake/module_manifest.cmake")
set(modules tensor math graphics camera voxel procgen model3d asset_import asset_graphics)
foreach(name IN LISTS EVE_ALL_MODULES)
    if(EVE_MODULE_${name}_REQUIRED)
        list(APPEND modules "${name}")
    endif()
endforeach()

# The minimal preset also includes gameplay modules. Restrict it to the
# transitive dependencies of our roots and the engine's mandatory modules.
set(queue ${modules})
while(queue)
    list(POP_FRONT queue name)
    if(NOT name IN_LIST EVE_ALL_MODULES)
        message(FATAL_ERROR "Unknown EVEngine module: ${name}")
    endif()
    foreach(dep IN LISTS EVE_MODULE_${name}_DEPS)
        if(NOT dep IN_LIST modules)
            list(APPEND modules "${dep}")
            list(APPEND queue "${dep}")
        endif()
    endforeach()
endwhile()
list(REMOVE_DUPLICATES modules)
list(SORT modules)
message(STATUS "Voxelier engine modules: ${modules}")

set(options
    -DEVENGINE_PROFILE:STRING=minimal
    -DEVENGINE_BUILD_HOST:BOOL=OFF
    -DEVENGINE_BUILD_DEMO:BOOL=OFF
    -DEVENGINE_MODULE_LINKAGE:STRING=OBJECT
    -DBUILD_TESTING:BOOL=OFF)
if(WIN32)
    list(APPEND options "-DCMAKE_PROJECT_EVEngine_INCLUDE:FILEPATH=${CMAKE_CURRENT_LIST_DIR}/EngineShaderc.cmake")
endif()
if(NOT CMAKE_CONFIGURATION_TYPES)
    list(APPEND options "-DCMAKE_BUILD_TYPE:STRING=${CMAKE_BUILD_TYPE}")
endif()
foreach(name IN LISTS EVE_ALL_MODULES)
    if(name IN_LIST modules)
        list(APPEND options "-DEVENGINE_MODULE_${name}:BOOL=ON")
    else()
        list(APPEND options "-DEVENGINE_MODULE_${name}:BOOL=OFF")
    endif()
endforeach()
ExternalProject_Add(voxelier_engine
    SOURCE_DIR "${engine}"
    BINARY_DIR "${CMAKE_CURRENT_BINARY_DIR}/engine"
    DOWNLOAD_COMMAND ""
    UPDATE_COMMAND ""
    CMAKE_CACHE_ARGS ${options}
    BUILD_ALWAYS TRUE
    INSTALL_COMMAND ""
    STEP_TARGETS configure)

add_custom_target(check_modules
    COMMAND "${CMAKE_COMMAND}" "-Dengine_build=${CMAKE_CURRENT_BINARY_DIR}/engine"
            "-Dexpected=${modules}" -P "${CMAKE_CURRENT_SOURCE_DIR}/cmake/CheckModules.cmake"
    DEPENDS voxelier_engine-configure
    VERBATIM)
