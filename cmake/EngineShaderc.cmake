# Hostless EVEngine skips Vulkan discovery but EVGraphics still uses the
# in-process compiler when it finds the SDK's shaderc_combined library.
function(voxelier_shaderc_headers)
    if(TARGET EVGraphics AND EVE_SHADERC_LIB)
        get_filename_component(lib_dir "${EVE_SHADERC_LIB}" DIRECTORY)
        find_path(voxelier_shaderc_dir shaderc/shaderc.h
            HINTS "${lib_dir}/../Include" "$ENV{VULKAN_SDK}/Include"
            NO_DEFAULT_PATH NO_CACHE REQUIRED)
        target_include_directories(EVGraphics PRIVATE "${voxelier_shaderc_dir}")
        message(STATUS "EVGraphics shaderc headers: ${voxelier_shaderc_dir}")
    endif()
endfunction()
cmake_language(DEFER CALL voxelier_shaderc_headers)
