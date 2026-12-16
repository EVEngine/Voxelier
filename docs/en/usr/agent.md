# Agent authoring {#agent_en}

## Connect a client

```sh
voxelier scene examples/scenes/village.json village.vox
voxelier analyze village.vox
voxelier build examples/courtyard.nut courtyard.vox
voxelier mcp --root examples/scenes
```

The last command waits for newline-delimited JSON-RPC on standard input. Adapt both absolute paths in this example for clients using mcpServers. The core build exposes twenty tools. EVEngine builds add preview, lighting, sheets and refinement for twenty-four total. See @ref pro_en for mesh and PNG exceptions.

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
