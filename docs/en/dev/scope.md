# Scope and roadmap {#scope_en}

Voxelier is an agent-native voxel asset studio. External agents supply reasoning. Voxelier owns deterministic modeling, inspection, render feedback, scene-graph export and game packaging. EVEngine owns the runtime. World generation, the shared editor and Jolt physics remain optional. Exchange files with Avatelier without linking it.

- 0 Infrastructure. Trimmed engine, core and engine CI on Windows, Linux and Mac, bilingual docs.
- 1 Sparse cells, default and explicit palettes, PACK, emission and local scene extraction work. `graph` and `voxelier_graph` write a MagicaVoxel scene graph.
- 2 Primitives, curves, selections, CSG, symmetry, rotation, extrusion, quantization and painting work.
- 3 Squirrel build and edit are available. The stdio MCP server and seeded planters are available.
- 4 Feedback. Orthographic CPU and Vulkan rendering work. Component diagnostics and optional floating island removal are available.
- 5 Composition. Named parts, layers, instances and static scenes. Embedded Squirrel generators cover buildings, plants and furniture.
- 6 Static mesh voxelization, component tracks, frame edits and transparent sprite sheets are available.

The primary path is the studio loop: recipe or reference → editable scene → inspect and render → flattened VOX, scene-graph VOX, GLB and EVEngine packages. A traditional modeling GUI and in-process AI training stay outside scope. Rigid skin and EVEngine packaging are available. Saltwind, Atlas and physics baking are optional chapters in the agent guide.
