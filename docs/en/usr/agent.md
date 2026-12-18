# Agent authoring {#agent_en}

## Project batches and asset search

Create an empty workspace and copy examples/scenes/village.json into it. The first command uses only Python's standard library and the CLI. The next two enable MCP project tools without CLIP.

```sh
python tools/workspace.py --voxelier ./voxelier --root workspace batch examples/batch.json
python -m pip install mcp==1.30.0
python tools/mcp_server.py config --projects --voxelier ./voxelier --root workspace
```

- voxelier_batch accepts the contents of examples/batch.json. Group 1 to 24 steps with at least one output into a revision. Use tool with or without the voxelier_ prefix, arguments, optional as and tags. Later inputs can refer to `@village`. Use new output filenames and the current revision for each batch. Files total at most 256 MiB. External mesh sidecars are unsupported. Adding --model also enables vision steps with available weights.
- voxelier_session accepts action list, status, undo or redo. Supply project except for list. Pass the last returned revision for optimistic concurrency. Names and aliases start with a lowercase letter followed by lowercase letters, digits, underscores or hyphens, up to 40 characters.
- voxelier_search accepts query, offset and limit. With project it searches active filenames, aliases and tags. Without project it searches workspace filenames including old versions. CLI project and search accept a JSON argument file.
- Supply progressToken for per-step MCP updates through committed. CLI progress goes to stderr and the JSON result to stdout.

Undo the example with the following voxelier_session arguments. Use redo with the returned revision to restore it.

```json
{"action":"undo","project":"garden","revision":1}
```

Undo changes aliases while preserving physical files. A new batch after undo clears the redo branch. Retain the hidden project JSON and referenced files. Direct calls outside a batch are untracked. Ordinary failures roll back new files. A hard crash can leave partial outputs and a lock directory. Verify no writer remains and inspect outputs before clearing a stale lock. Only use trusted roots.

## Discover tools and generate a configuration

Create a dedicated workspace directory first. Replace ./voxelier with the actual executable path. The config command prints an mcpServers entry without changing client settings. Regenerate it after moving files. Native stdio needs no Python.

```sh
./voxelier doctor
./voxelier tools
./voxelier tools iterate
python tools/mcp_server.py config --voxelier ./voxelier --root workspace
```

Use voxelier_doctor for build features. vulkanCompiled does not probe a GPU. voxelier_files lists the first 256 supported filenames in sorted order, excluding links and subdirectories. Use voxelier_models to inspect local models, voxelier_extract with a zero-based index, and voxelier_pack with sources in order. PACK requires 2 to 256 matching palettes and materials. Always use fresh outputs. Native tool errors return error, hint and required.

Read `voxelier://guide/catalog` and `voxelier://guide/workflows` from a resource-aware client. The review_voxel prompt takes a source filename and asks the client to perform a read-only review.

## Unified vision server

Use a Python 3.12 virtual environment and the engine build. Copy benchmark/v1/courier.png into workspace. Replace the native server config with the one printed below, then call voxelier_vision with the example arguments.

```sh
python -m pip install -r tools/requirements-mcp.txt
python tools/fetch_clip.py clip32
python tools/mcp_server.py check --voxelier ./voxelier --root workspace --model clip32
python tools/mcp_server.py config --voxelier ./voxelier --root workspace --model clip32
```

```json
{"source":"courier.png","output":"courier.vox","category":"character","goal":"A delivery robot with glowing eyes","edge":48,"rounds":2}
```

This configuration exposes 36 tools. Optional tone accepts warm or cool. The tool returns a PNG, scores, decisions and reviewHoldout, writing only the final VOX. If the held-out view regresses, inspect additional views with voxelier_preview. Export via voxelier_game with source, output, lod 0 and rig []. For full trial files see @ref vision_en . Missing weights cause check to exit nonzero while native tools remain available. Configs contain local absolute paths.

## Connect a client

```sh
voxelier scene examples/scenes/village.json village.vox
voxelier analyze village.vox
voxelier build examples/courtyard.nut courtyard.vox
voxelier mcp --root examples/scenes
```

The last command waits for newline-delimited JSON-RPC on standard input. Adapt both absolute paths in this example for clients using mcpServers. The core build exposes 28 tools. EVEngine builds add preview, lighting, sheets and refinement for 32 total. See @ref pro_en for mesh and PNG exceptions.

```json
{
  "mcpServers": {
    "voxelier": {
      "command": "C:/Voxelier/voxelier.exe",
      "args": ["mcp","--root","C:/Voxelier/examples/scenes"]
    }
  }
}
```

Use a dedicated trusted directory with no concurrent untrusted writers. Choose new filenames, using ASCII letters, digits, underscores and hyphens followed by .json or .vox. Paths, links and overwrites are rejected. Requests and JSON files have a 1 MiB limit each. MCP accepts structured edits only. Run trusted scripts locally.

## Recolor just the inn

1. Ask voxelier_catalog for generator ranges, commands and an example. Pass scene and output to voxelier_create for new designs.
2. Inspect village.json with voxelier_inspect. Check instance names, world bounds, overlaps, template counts and source. Instance sizes include occluded cells. The total counts each visible position once.
3. Call voxelier_patch with these arguments or save them in patch.json and run `voxelier call voxelier_patch patch.json --root examples/scenes`. Objects merge, arrays replace and null deletes a key. Editing parts.house changes both buildings. This patch affects only inn.

```json
{
  "source":"village.json",
  "output":"spring.json",
  "patch":{"instances":{"inn":{"remap":{"5":9,"6":10}}}}
}
```

4. Run voxelier_analyze on spring.json. Face neighbors connect. The floating count includes islands with no cell at Z=0, while singletons counts one-cell islands. The first 128 details include bounds and scene owners. Check suspended decorations before calling voxelier_repair with source, output and max_size. It drops only floating islands up to the threshold, refusing an empty result, and saves a new VOX.
5. Use voxelier_preview with source and view, e.g. three-quarter, for a 320px CPU PNG. Pass source and output to voxelier_export. Keep JSON for editable structure. VOX flattens visible layers and retains materials. Extract a local model first for external multi-model files.

## Composition

Use Z up, size 1–256 per axis, up to 64 layers, 64 parts, 512 instances and 1048576 occupied scene cells. Each part uses a local 64 cubed canvas. Set palette with color, emit, metal and glass commands. Slot 7 defaults to glowing amber. For custom geometry use generator custom and edits such as `[["box",0,0,0,4,4,2,3]]`. Each list accepts up to 256 commands. See @ref user_en for arguments.

Part edits precede instance edits. Rotate with turns in counterclockwise quarter turns about Z, then align the occupied minimum corner to at. Use remap to change palette IDs. Later layers win. Within each layer later names in lexical order win. Hidden layers still validate. Keep at least one visible cell.

## Squirrel library

```js
size(40,32,32);
vx.palette();
vx.house(0,10,0);
vx.tree(26,10,0,4);
vx.planter(7,4,0,8,42);
```

Trusted scripts have vx.house, vx.tree, vx.pine, vx.table, vx.bench, vx.lamp and vx.planter. Pass the origin first, then the positional args from the catalog. The last planter argument is a seed from 0 through 65535. The build embeds stdlib/voxelier.nut.
