# Voxelier

The default branch is `dev`. Target it for development pull requests.
Use `main` for stable sources and [Releases](https://github.com/EVEngine/Voxelier/releases/latest)
for published binaries. CI checks pushes and pull requests on both branches.
Development builds and pull requests provide a seven-day HTML preview
in the Documentation workflow. Only `main` deploys the public site.

Agent-native voxel asset studio for game developers. Build a model from a text
recipe or reference, inspect it as JSON, write a MagicaVoxel scene graph and
export MagicaVoxel VOX 150 or GLB.

[中文快速入门](docs/usr/start.md) · [Quick start](docs/en/usr/start.md) · [功能边界](docs/dev/scope.md) · [Roadmap](docs/en/dev/scope.md)

## Native JoVox-64 Robust verification

The optional `voxelier_jovox` plugin loads the Robust F32 safetensors checkpoint
and runs inside the EVEngine host. The validation uses two fixed 1024-channel
condition tokens (sine and cosine, amplitude 0.001) and zero negative context.
It runs all 30 blocks, 12 attention heads, two hierarchy levels, 72 sampling steps
and up to eight cleanup steps with guidance 1.5 and greedy slot predictions.
The sampler uses seed 0 with the native C++ random generator. This CPU path
uses float32, EVEngine TF eager operators and OpenBLAS for matrix products.
The generated asset contains single-color occupancy in the original XYZ grid.
Use the image entry point below for DINOv3 conditioning.

On Linux, use an EVEngine SDK with its matching `eve` executable and OpenBLAS
development headers. From the Voxelier checkout:

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF \
  -DVOXELIER_WITH_EVENGINE=OFF -DVOXELIER_WITH_JOVOX=ON -DEVEngine_DIR="$SDK/cmake"
cmake --build build --target voxelier_jovox voxelier -j4
export JOVOX_PLUGIN="$PWD/build/voxelier_jovox.so"
export JOVOX_WEIGHTS="$PWD/model.safetensors" JOVOX_OUTPUT="$PWD/robust.vox"
curl -fL --retry 3 -o "$JOVOX_WEIGHTS" \
  'https://huggingface.co/xiangjuntang/JoVox-64/resolve/main/jovox64_robust/model.safetensors'
echo "02269a361d68a612ff8d8297d945bae6751f7d5c9bbe8bdc6f1df6b3917f860c  $JOVOX_WEIGHTS" | sha256sum -c -
OPENBLAS_NUM_THREADS=8 "$SDK/bin/eve" run --no-window \
  -r "$PWD/examples/jovox/generate.nut" examples/jovox
build/voxelier inspect "$JOVOX_OUTPUT"
```

`SDK` points to the SDK root. The build above uses the SDK for inference and
the portable Voxelier CLI for inspection. Use a fresh output path. The plugin
reads the emitted VOX back and checks every occupied coordinate before returning.
The standalone point-embedding fixture runs with
`eve run --no-window -r "$PWD/examples/jovox/main.nut" examples/jovox`.

Model and algorithm sources: [JoVox-64 Robust weights](https://huggingface.co/xiangjuntang/JoVox-64/tree/main/jovox64_robust),
[JoVox](https://github.com/yuyujunjun/JoVox/tree/ef8d3a2) and
[TRELLIS.2](https://github.com/microsoft/TRELLIS.2/tree/5565d24).

### Image conditioning and logit checks

The native image entry accepts a prepared 512×512 RGBA PNG. Set `DINOV3_DIR`
to an authorized local copy of `facebook/dinov3-vitl16-pretrain-lvd1689m`
containing `config.json` and `model.safetensors`. The plugin decodes the PNG,
performs the Robust alpha crop and normalization, and runs the 24-layer
ViT-L/16 encoder to supply all 1029 tokens to JoVox. With the environment
from the build example:

```sh
export JOVOX_IMAGE="$PWD/apple.png" JOVOX_OUTPUT="$PWD/apple.vox"
"$SDK/bin/eve" run --no-window -r "$PWD/examples/jovox/image.nut" examples/jovox
```

For a fixed-feature diagnostic, create a scratch directory, set
`JOVOX_TRACE_DIR` to its absolute path and run `generate.nut` with a fresh
output path. The trace records positive and negative logits and model inputs
at steps 1, 40 and 80, and compares guided versus zero-condition argmax at
every reveal. The optional PyTorch oracle runs upstream JoVox with a CPU
scaled-dot-product attention adapter. Supply an upstream checkout with its
pinned TRELLIS.2 source in `third_party/TRELLIS.2`:

```sh
python tests/jovox_parity.py --jovox "$JOVOX_SOURCE" --weights "$JOVOX_WEIGHTS" --trace "$JOVOX_TRACE_DIR"
```

## Optional visual feedback

[视觉模型与艺术指导](docs/usr/vision.md) · [Offline CLIP art direction](docs/en/usr/vision.md)

Use `tools/vision.py` with the renderer build for goal-conditioned edits and
held-out render scoring. Weights are downloaded separately.

## AI creation benchmark

[真实生成图评测](docs/usr/benchmark.md) · [Reproduce the benchmark](docs/en/usr/benchmark.md)

Run `voxelier author benchmark/v1/courier.png robot.vox character 48`.
Use `python tools/benchmark.py --voxelier ./voxelier --output run1` for all
12 offline cases. The four original generated sheets and prompts are pinned
in [v1](benchmark/v1/manifest.json). Material and part labels are heuristic.

For bounded render feedback use `voxelier iterate benchmark/v1/courier.png fitted.vox character 48 6`.
The MCP equivalent is `voxelier_iterate`. Add `--steps 6` to the benchmark to compare
the original and fitted model against the same registered images.

## Multi-view reconstruction

[多视图重建](docs/usr/views.md) · [View registration and generation](docs/en/usr/views.md)

Export aligned color and depth maps with `voxelier project`. Use
`voxelier reconstruct views.json model.vox`, compare the projections and correct
a copy. The optional Python and Pillow adapter accepts a local four-view sheet
or an explicitly configured image service. Run
`python tests/views_provider.py path/to/voxelier` for a loopback test.

## Creative tools

[参考图与反馈](docs/usr/creative.md) · [References and feedback](docs/en/usr/creative.md)

```sh
voxelier build examples/moth.nut moth.vox
voxelier sprite moth.vox front.png front 256
voxelier reference front.png volume.vox 64 14 round 16
voxelier style volume.vox lilac.vox orchid
voxelier refine lilac.vox tuned.vox three-quarter 4
```

Use the engine build for sprite and refine. Both builds support symmetry,
palette transfer, scoring and automatic rigid walk rigs for upright bipeds.

## Game assets

[游戏资产生产管线](docs/usr/game.md) · [Game asset pipeline](docs/en/usr/game.md)

Export a scene with `voxelier game examples/scenes/village.json village.glb 0`.
Use `tools/cook.py` with the EVEngine SDK for validated EVA and EVPACK packages.
Texture decoding uses [stb_image](third_party/stb/LICENSE).

## Professional authoring

[专业体素创作](docs/usr/pro.md) · [Mesh, sculpting, animation and lighting](docs/en/usr/pro.md)

```sh
voxelier build examples/highlands.nut hills.vox
voxelier voxelize examples/gem.obj gem.vox 64 solid
voxelier animate examples/walk.json walk.vox
voxelier sheet examples/walk.json examples/ranger.png three-quarter 256 4
```

Open examples/player.html after generating the atlas. The engine build exposes
33 MCP tools including lighting and transparent sprites. The portable core
provides 29. Static glTF/GLB parsing uses [cgltf](third_party/cgltf/LICENSE).

## Agent workflow

[Agent 创作指南](docs/usr/agent.md) · [Agent guide](docs/en/usr/agent.md)

Run `voxelier doctor` for build capabilities, `voxelier tools` for JSON schemas
or `voxelier tools iterate` for one tool. Generate a client configuration with
`python tools/mcp_server.py config --voxelier ./voxelier --root workspace`
using an existing workspace. The optional Python launcher with `--projects` adds
`voxelier_session`, `voxelier_batch`, `voxelier_search` and eighteen world tools including `voxelier_stream` for [on-demand reads](examples/atlas_stream.json), `voxelier_revision` for [three-way merges](examples/atlas_merge.json), `voxelier_atlas` for [partitioned exports](examples/atlas.json), `voxelier_spatial` for [road access queries](examples/access.json), `voxelier_nature` for seeded landscapes, `voxelier_network` for shared streets, terraced roads, stairs, tunnels and overpasses, `voxelier_route` for obstacle-aware path planning and `voxelier_stitch` for automatic socket selection and rotation.
See [Saltwind harbor](docs/en/usr/agent.md) for independent prefab builds, anchor placement and shared-mesh GLB and VOX scene export. Supplying
`--model` enables project tools and local CLIP (51 tools in total).
Extend Saltwind with [six biomes](examples/biomes.json), connected waterfalls, lakes, caves and habitat-specific resources via `--nature` or `voxelier_nature`. See the [agent guide](docs/en/usr/agent.md).

Generate a [standalone valley](examples/valley.json) with `python tools/world.py - valley --nature examples/valley.json --voxelier ./voxelier`. See the [nature guide](docs/en/usr/agent.md#generate-natural-assets) for forest planting and Saltwind.

Try [the batch example](examples/batch.json) with a copy of
`examples/scenes/village.json` in a fresh workspace. See the Agent guide for setup and recovery.

Start `voxelier mcp --root <existing-project-directory>` as a stdio
subprocess. Ask the client to call `voxelier_catalog` first, create a JSON
scene, patch a named instance, analyze it, preview it in engine builds
and export a flattened VOX. Keep the JSON to retain editable layers.
Try `voxelier scene examples/scenes/village.json village.vox`,
`voxelier graph examples/scenes/village.json village-graph.vox` and
`voxelier analyze village.vox` directly.

CTest uses Python 3. For a separate SDK interoperability test install
`mcp>=1.20,<2` in a virtual environment and run
`python tests/sdk_client.py path/to/voxelier`.
The executable embeds [nlohmann/json 3.12.0](third_party/nlohmann/LICENSE.MIT).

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

## Scripted lighthouse

```sh
./build/core/voxelier build examples/beacon.nut day.vox
./build/core/voxelier edit day.vox examples/night.nut night.vox
./build/core/voxelier inspect night.vox
```

Trusted Squirrel scripts can draw solids and curves, apply Boolean operations,
transform selections, colour surfaces and quantize palettes. Use
`emit(16,100,2)` for an emissive palette entry. MagicaVoxel 0.99.7.2
recognizes the generated MATL properties. The engine-enabled CLI renders directly from the voxel grid.

Read VOX 150/200, extract local models and write single models, PACK files or
scene graphs.
See the [command reference](docs/en/usr/start.md) for limits and the
[VOX specification](https://github.com/ephtracy/voxel-model) for the format.
The bundled Squirrel VM carries its [upstream notice](third_party/squirrel/COPYRIGHT).
Scripts execute locally without a time or memory sandbox.

## EVEngine and documentation

See [开发指南](docs/dev/build.md) or [integration build](docs/en/dev/build.md).
The default configuration builds EVEngine from a submodule. Its surface
export uses the EVEngine CPU face decoder. For headless rendering build the voxelier target with the default engine configuration.
The Vulkan SDK with glslc enables GPU tracing. The shader is embedded in the executable.
CPU tracing uses the same source. The core-only build excludes both renderers.

```sh
voxelier render night.vox --renderer pathtrace --samples 128 --size 768 --output lamp.png
voxelier render day.vox --views iso,front,top --output views.png
```
Use `voxelier surface cabin.vox cabin.obj` for uncoloured Z-up quads.

Build the bilingual site without submodules using Doxygen:

```sh
cmake -S docs -B build/docs
cmake --build build/docs --target docs
```

Open build/docs/html/index.html. CI runs the core and trimmed engine suites on
Linux, macOS and Windows. Select GitHub Actions as the Pages source to enable
publishing from main.

## Optional world tools

Saltwind world generation, Atlas streaming, the shared editor and Jolt baking
remain available. They are optional studio extras. See the [agent guide](docs/en/usr/agent.md).

The EVEngine build with Vulkan 1.1 and glslc includes `voxelier_live`. Keep it
alongside the CLI for MCP image feedback. See the [camera and streaming guide](docs/en/usr/agent.md#live-atlas)
and [example camera](examples/camera.json).

### Six-part rowing boat

With the native plugin and weights configured, set `EVE_BIN` to the engine
executable and run `bash examples/jovox/rowing-boat/generate.sh build/boat`.
The script generates six 64³ grids from the six reference PNGs. Node.js colors
and assembles the parts into a static VOX and a glTF scene with independent
oarlock yaw and oar pitch joints. The example uses seed 0 and 16 sampling steps
plus eight cleanup steps. Use a fresh output directory when changing inputs.

[Download the six colored parts and assembled VOX and GLB](examples/jovox/rowing-boat/boat-models.zip)
or [compare the assembly with the AI concept](examples/jovox/rowing-boat/comparison.png).
