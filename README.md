# Voxelier

Deterministic voxel art for coding agents and game developers. Build a small
model from a text recipe, inspect it as JSON and export MagicaVoxel VOX 150.

[中文快速入门](docs/usr/start.md) · [Quick start](docs/en/usr/start.md) · [功能边界](docs/dev/scope.md) · [Roadmap](docs/en/dev/scope.md)

## Try the cabin

From the repository root with CMake 3.24+ and C++20, using a single-config generator:

```sh
cmake -S . -B build/core -DVOXELIER_WITH_EVENGINE=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build build/core
ctest --test-dir build/core --output-on-failure
./build/core/voxelier build examples/cabin.txt cabin.vox
./build/core/voxelier inspect cabin.vox
```

For Visual Studio use --config Release, pass -C Release to CTest and run
build/core/Release/voxelier.exe. Choose a fresh output filename each time.

```json
{"size":[24,20,20],"voxels":3426,"colors":9}
```

The [recipe](examples/cabin.txt) uses inclusive boxes and explicit colours.
The reader currently accepts the strict SIZE, XYZI, RGBA single-model subset
of the [VOX specification](https://github.com/ephtracy/voxel-model).
Unsupported chunks fail instead of silently discarding scene information.

## EVEngine and documentation

See [开发指南](docs/dev/build.md) or [integration build](docs/en/dev/build.md).
The default configuration builds EVEngine from a submodule. Its surface
export uses the EVEngine CPU face decoder. The renderer is not connected yet.
Use `voxelier surface cabin.vox cabin.obj` for uncoloured Z-up quads.

Build the bilingual site without submodules using Doxygen:

```sh
cmake -S docs -B build/docs
cmake --build build/docs --target docs
```

Open build/docs/html/index.html. CI runs the CPU suite on Linux, macOS and
Windows, and the trimmed engine on Windows. Select GitHub Actions as the Pages
source to enable publishing from main.
