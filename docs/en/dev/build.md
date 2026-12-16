# Developer build {#dev_en}

The CPU library sorts integer coordinates for deterministic output. Tests cover boundaries, malformed inputs, truncation and a cabin round trip.

For integration install Git, CMake 3.24+, C++20, Python 3 and Vulkan SDK. Initial configuration needs network access.

```sh
git submodule update --init --recursive
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release --target check_modules
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

The manifest in the EVEngine submodule drives dependency selection in cmake/EVEngine.cmake. The engine builds separately in build/engine. CPU file tools run without a GPU. Publish upstream commits before updating the gitlink.

Install Doxygen, run cmake -S docs -B build/docs then cmake --build build/docs --target docs and open build/docs/html/index.html.
