# Developer build {#dev_en}

The CPU library sorts integer coordinates for deterministic output. Tests cover boundaries, malformed inputs, truncation and a cabin round trip.

For integration install Git, CMake 3.24+, C++20, Python 3 and Vulkan SDK. Initial configuration needs network access. CI builds the core and trimmed engine on Windows, Linux and macOS. On Linux, install `glslc`, Vulkan headers and the X11/Wayland development packages used by the trimmed engine window module.

```sh
git submodule update --init --recursive
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --target check_modules
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

The manifest in the EVEngine submodule drives dependency selection in cmake/EVEngine.cmake. The engine builds separately in build/engine. CPU file tools run without a GPU. Publish upstream commits before updating the gitlink.

Install Doxygen, run cmake -S docs -B build/docs then cmake --build build/docs --target docs and open build/docs/html/index.html.

## MagicaVoxel 0.99.7.2 emission regression

Build day.vox and edit it into night.vox. In Render select slots 11 and 12.
Expect Emit with Emission / Power of 70 / 1 and 100 / 2 respectively.
Set Sun 0 and Sky 45. Capture a frame. Change both slots to Diffuse without
moving the camera and compare the platform and doorway. Leave the source file unchanged.

Observed on Windows with the official portable build. All 15 bundled examples passed
inspect. `voxelier graph` writes instances, layers and baked rotations; CTest compares
visible occupancy with the flattened export. py-vox-io 0.1 was used as
an independent check and is not a runtime dependency.
