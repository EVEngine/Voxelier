# Agent authoring {#agent_en}

The studio path is recipe or reference, editable JSON scene, inspect, render and export. `voxelier scene` writes a flattened VOX. `voxelier graph` writes a MagicaVoxel scene graph. The Saltwind, Atlas and physics sections below are optional world tools.

## Split a world into independent modeling tasks

The agent supplies a structural layout. Generate Saltwind with the commands below. Use fresh output names. Build the tower and ship on separate workers if desired. Edit port.json before the final command to rebuild changed assets.

```sh
python examples/harbor.py port.json
python tools/world.py port.json --plan
python tools/world.py port.json tower --target spire6 --voxelier ./voxelier
python tools/world.py port.json ship --target cog0 --voxelier ./voxelier
python tools/world.py port.json town --reuse tower --reuse ship --jobs 4 --voxelier ./voxelier
python tools/world.py port.json revision --reuse town --voxelier ./voxelier
```


- Set size in Z-up cells. Each entry in assets specifies size, palette (inherits the global array of RGB hex strings) and boxes. Each box has inclusive XYZ endpoints followed by a one-based color. Alternatively set source to a flat single-model VOX with RGBA, text recipe or native scene JSON in the same directory.
- Each entry in nodes names an instance. Set asset, local grid vertex at and counterclockwise quarter turns around Z via turns. Omit asset for a group. Use parent to nest groups or template to instantiate a local node dictionary from templates. Expanded names join path elements with double underscores.
- Define named local vertices under anchors. Replace at with snap using from for the moving anchor, target and to for the destination instance and anchor, and optional offset in target axes. Rotation inherits from the parent.
- plan.json records dependencies, parallel waves and blocked tasks. Missing sources allow other targets to compile. Reuse checks source, executable and product hashes. Each assembly rechecks bounds, voxel overlap and vertical contact across the whole world. Contact alone does not imply physical stability. chunks.json indexes instances in 128 by 128 columns.
- manifest.json records world poses. world.vox shares a palette across scene nodes. world.glb shares meshes in Y-up space. overview.png is a top projection. Limits are 256 assets, 4194304 library cells, 32768 nodes, 32 million instantiated cells, 255 VOX materials and 16777216 overview pixels.

### Automatically connect modules

After the harbor build, run the following to add twenty walkways and two wall sections.

```sh
python examples/harbor_stitch.py port.json coast.json links.json
python tools/world.py coast.json joined --stitch links.json --reuse town --voxelier ./voxelier
```

Define ports on an asset using the same names as anchors. Each port specifies kind, face (0, 1, 2, 3 for +X, +Y, −X, −Y) and optional role (in, out or both). Typed snaps reserve both ports and infer rotation from opposing faces. They require face contact at the anchor and disallow offsets. Plain anchors retain their original behavior.

Pass an array of steps to --stitch or use voxelier_stitch with source, output and steps. Each step requires key and asset. Use near [x,y,z] to rank ports by distance or restrict choices with target, from and to. A target may be an earlier step. Search tries up to 4096 pairs across 128 steps, backtracking around collisions, gaps, bounds and missing vertical support. Inspect report.json for choices and retries. Reopen scene.json to edit the resulting snap links.

### Route roads, walls and bridges

Run after the harbor stitching example. The generated requests specify endpoints and module choices without intermediate waypoints.

```sh
python examples/harbor_routes.py joined/scene.json island.json routes.json
python tools/world.py island.json paved --route routes.json --reuse joined --voxelier ./voxelier
```

Use voxelier_route with source, fresh output JSON and routes. Each request specifies key, kind, modules (asset IDs), pitch (even width in cells), start and end (inclusive tile centers at base Z). Optional startFace and endFace specify directions of travel using the same numbering as ports. Without these, endpoints use straight tiles with free orientation.

Use square tiles with entry and exit ports of the requested kind centered on opposing or adjacent edges. Align both middle cells at a common seam height. Provide straight, left and right variants. A* charges one per tile plus one per bend. It checks actual occupied cells, world bounds and vertical support. Routes reserve space in input order. On failure no output is published. Inspect routes in report.json for centers, module transforms, search counts and rejection reasons. The resolved scene retains editable snaps.

Routing supports one elevation per path, up to 32 requests, 120 tiles and 50000 expanded states per path. Model bridge piers in the modules. The planner does not calculate structural loads, slopes or intersections.

### Build a shared street network

Use the stitched harbor as input for this alternative to independent routes. The example connects the castle gate, town hall, stalls, market and piers.

```sh
python examples/harbor_network.py joined/scene.json district.json network.json
python tools/world.py district.json streets --network network.json --reuse joined --voxelier ./voxelier
```

Call voxelier_network with source, fresh output JSON and network. Set key to a unique prefix, pitch to an even cell width from 4 to 32, and entrances to a dictionary of world XYZ street centers or {target, anchor} references. Use approach points on clear ground at a common height and lattice. Provide links as pairs of entrance IDs for primary corridors. The planner connects remaining components and attaches unserved entrances by local roads. An inaccessible entrance fails the build.

List water asset IDs under water. A crossing requires full water coverage below the deck and straight access to both banks. clearance reserves vertical space above the ground, default 4. Set colors with one-based palette IDs for main, branch, border, junction, deck and post. The planner uses cardinal directions, generates editable assets from the final neighbor masks, and verifies the compiled surface. The network section in report.json lists paths, junctions, entrances, bridge spans and surface reachability. Network masks use east 1, north 2, west 4, south 8. To replan, edit the original request and use the earlier output with --reuse.

### Terrain and separated levels

Extend the streets example with a hillside district. Open highland/report.json to inspect the sampledGround arrays, rise per grade, clearance, excavation list, crossing cells and verified centerline count.

```sh
python examples/harbor_heights.py streets/scene.json heights.json grade.json
python tools/world.py heights.json highland --network grade.json --reuse streets --voxelier ./voxelier
```

The presence of terrain selects elevation mode in voxelier_network and --network. Set terrain.ground to supporting asset IDs. Only explicit instance IDs in terrain.excavate can be cut. These must be unrotated box recipes outside templates. Excavation creates a separate asset for the affected instance. The original recipe stays available.

Use an even pitch of 6 to 16, clearance of 3 to 32 cells including the road surface, and palette IDs under colors for main, border, ramp, stairs, tunnel, deck and post. Entrances are supported landing centers or target/anchor references with aligned XY positions and independent Z. All entrances must participate in a connected set of links. Example link `{"from":"inn","to":"eastGate","mode":"foot"}`. Road mode permits a one or two voxel rise per sloped tile. Foot mode additionally permits three or four using stairs. Turns and merges use level landings. Requests are processed in order within the endpoint elevation range, with a 75000 state budget. Transverse ground strips must be level. Compiled centerlines are checked for steps and headroom. Coincident XY coordinates at different heights create no connection. This geometric check does not simulate loads or vehicle physics.

### Generate natural assets

Start with a standalone valley, then add trees to selected land assets. The third command extends the earlier highland example.

```sh
python tools/world.py - valley --nature examples/valley.json --voxelier ./voxelier
python tools/world.py valley/scene.json grove --nature examples/replant.json --reuse valley --voxelier ./voxelier
python tools/world.py highland/scene.json reserve --nature examples/nature.json --reuse highland --voxelier ./voxelier
```

Use voxelier_nature with landscape and a fresh output JSON. Omit source to start empty. The landscape uses area [x,y,width,depth] in cells, an optional unique key, an unsigned 32-bit seed and any combination of these layers. Set expand to true to extend the positive XY bounds. Existing instances keep their transforms. Overlap fails validation.

- mountains uses peaks (1–24), height (relief scale up to 220) and snow (snowline Z). The mountain is a surface with vertical skirts and sparse interior support. Avoid treating it as solid terrain for excavation.
- river creates a single static channel and banks running toward the low Y edge. Its mouth is a zero-based four-cell column. Width in cells is four times (2 × radius + 1). drop sets total descent. The report verifies connected water columns and non-increasing downstream elevation.
- plants accepts count and species from fir, oak, birch, maple, shrub, flowers, reeds and boulder. In a plants-only request use ground with asset IDs from a source scene. Occupied sites are skipped. Check requested and placed counts in report.json.
- clouds uses count, scale (1–4) and minimum altitude. Only reproducible cloud geometry is exempt from ground contact checks. Other collision checks remain active.

Use multiples of four for terrain dimensions, 16–768 cells per side and at most 262144 cells of area. Large scenes must also fit the shared library budget. Changing plant count preserves terrain and river geometry. Use --reuse with a previous build to reuse unchanged assets.

### Biomes and water

Pass the same landscape to `voxelier_nature` or extend the previous reserve from the CLI.

```sh
python tools/world.py reserve/scene.json delta --nature examples/biomes.json --reuse reserve --voxelier ./voxelier
```

- Set biomes.base to auto for elevation and climate zoning (temperature and moisture each range from 0 to 100), or select forest, meadow, alpine, desert, swamp or beach. Add elliptical zones with kind, center and radius. beachDepth adds sand along the low Y edge.
- Measure XY coordinates from the area origin in 4×4 voxel cells. Radii, cave length and beachDepth also use cells. Set lakes[].level and optional fall in voxels for static water. Caves extend from entrance along positive Y with clearance in voxels. Leave space around features and keep their footprints separate.
- Enable scattering with plants.count. Set biomes.density by habitat (0–100 percent per candidate) and narrow biomes.species with e.g. `{"desert":["cactus","megalith"]}`. Spacing and terrain can reduce placement. See nature.plants and nature.biomes in report.json for actual totals, cell coverage, water connectivity and cave checks.

### Erosion, drainage and siting

```sh
python tools/world.py delta/scene.json reach --nature examples/evolution.json --reuse delta --voxelier ./voxelier
```

MCP accepts the same landscape.biomes.evolution object. Use at least 32×32 voxels. The first three rows along low Y form the sea. Omit manual river, lakes and caves. Planning uses the new area only. Final collision checks include the source scene.

- iterations (0–20) sets rainfall passes. Four-neighbor drainage, slope and upstream area determine sediment transport. catchment sets the minimum contributing area in 4×4 cells. An excessive threshold fails if no stream forms. Ponds fill to spill levels and export as static geometry.
- blend (0–5 cells) samples nearby habitat proportions. Zero preserves boundaries. With plants.count, canopy and understory get first choice, then ground resources fill remaining space. Layers share footprint exclusions.
- Optional sites select port, town and farm in that priority order. Ports require the coast. Farms need nearby water and at least half meadow or forest. Unsuitable terrain fails generation. Small structures are placed without road connections.
- See nature.evolution in report.json for sediment totals, drainage edges, layers and sites. Each site records world voxel coordinates (at), land rectangle, original height range (grade), waterDistance in cells and earthwork in summed absolute cell height changes.

### Population-driven harbor districts

```sh
python tools/world.py reach/scene.json borough --nature examples/settlement.json --reuse reach --voxelier ./voxelier
```

In MCP set landscape.biomes.evolution.population (1–500) in place of sites. Each side must span 80–256 voxels. Allow five residents per house, four houses per block, one farm per 40 people and one workshop per 60, rounding up. Each plan also includes a quay, market and gate.

The planner compares street offsets and shared elevations in the new area. It excludes flooded lots, favors forest and meadow for farmland and scores grading, crossings and proximity to market. Streets are four voxels wide with bridge decks over water. Land blocks measure 16×16 voxels. Insufficient land or asset budget fails generation. The district has its own roads without connections to previous streets.

Read nature.evolution.settlement in report.json for blocks, buildings (door and street in world coordinates), roads (tile origins), bridges (water tiles), capacity, gateClear and verifiedEntrances. Civic structures share a model. Access ends at doorsteps. Interiors are solid.

### Fortified river district and incremental growth

```sh
python tools/world.py borough/scene.json rivergate --nature examples/urban.json --reuse borough --voxelier ./voxelier
python tools/world.py rivergate/scene.json ramparts --nature examples/growth.json --reuse rivergate --voxelier ./voxelier
```

For voxelier_nature use each example as landscape and the previous scene as source with a fresh output. Use urban separately from other landscape modes. Saltwind reuses 64×64 sea tiles. Omit sea for scenes without those assets.

- Use a 104×104 voxel area. Supply urban.links as two existing road surface points [x,y,z] in ascending world Y, south and north of the area. Leave clear approaches, with offsets of 4–152 and 4–250 voxels respectively. The planner checks surface contact, conflicts, clearance and connectivity with unit steps.
- A seed generates terrain profiles unless supplied as 26 integers each. coast and ridge specify X by Y (1–3 and 18–20), river specifies Y by X (10–14). Adjacent values differ by at most one. Each cell spans four voxels. Roads and land share these profiles. Arbitrary existing terrain is not sampled.
- population covers only the new district at five residents per house. Keep the key, survey, links and scene.json boroughs metadata to append homes on reserved land inside the walls. Lack of frontage or model budget fails the build. See nature.urban for lot, facing, street, gates, roads, retained and reachable. Houses have solid interiors.

### Partitioned worlds and spatial queries

```sh
python tools/world.py ramparts/scene.json atlas --atlas examples/atlas.json --reuse ramparts --voxelier ./voxelier
python tools/world.py atlas --spatial examples/access.json
python tools/world.py atlas/scene.json updated --atlas examples/local_edit.json --reuse atlas --voxelier ./voxelier
```

Single-file limits still apply in ordinary mode. Atlas mode accepts 4096 assets and 16,777,216 library voxels with the existing 32,768 node and 32 million instantiated voxel limits. Pass {} to partition a scene. Each region spans 128×128 voxels at full height. Rotated models are clipped at voxel boundaries. Each VOX page holds up to 256 models and 255 materials. Add the region origin in atlas.json to local coordinates. Use world.glb for the whole scene. The PNG overview is omitted above 16 megapixels.

- voxelier_atlas takes source, output and request. Start with a project JSON filename, then pass a prior atlas directory name as source for reuse. Choose a fresh directory name for output. Define libraries by namespace and local prefab name. Reference namespace_name. Each region includes library.json for dependencies and spatial.json for footprints and semantic evidence.
- Supply area as [x,y,width,depth]. Use put to add or replace standalone nodes, remove to delete them and generate for local nature requests. Both original and resulting bounds must fit. Compilation and VOX page reuse are hash-based. Validation, indexing and the combined GLB still process the whole world.
- voxelier_spatial accepts a source directory and query such as `{"area":[1152,768,128,128],"kind":"building","limit":20}`. Use offset to paginate. Results use actual XY occupancy and identify instances. Tags override generator metadata, ports, naming and shape heuristics. Set tags by asset to road, building, terrain, water, vegetation, cloud or prop.
- Include a second rectangle to in query to rank facing road edges by clearance, distance and grade. Previous links appear separately under surveyed. Validate proposed corridors with a route planner.

### Streaming and concurrent snapshots

Use the preceding updated atlas as workspace/Origin. Versions are fresh named directories in the same workspace. The first two commands may run concurrently.

```sh
python tools/world.py workspace --revision examples/atlas_west.json --voxelier ./voxelier
python tools/world.py workspace --revision examples/atlas_east.json --voxelier ./voxelier
python tools/world.py workspace --revision examples/atlas_merge.json --voxelier ./voxelier
python tools/world.py workspace --stream examples/atlas_stream.json
python tools/world.py workspace --revision examples/atlas_restore.json --voxelier ./voxelier
```

- Send the same files as arguments to voxelier_stream and voxelier_revision. Query `{"source":"Union","query":{"action":"history"}}` or `{"source":"Union","query":{"action":"diff","against":"Origin"}}`.
- Streaming opens the catalog plus requested pages. capacity bounds resident regions and budget bounds raw page, library and index bytes, excluding runtime overhead. Each request owns its LRU. Persist atlas_stream.Stream in Python for load, release and stats across calls. Legacy atlases populate index fingerprints on the first build.
- edit takes an Atlas patch. merge compares source as common ancestor against left and right per node, asset, library membership and tag. Check published and conflicts for divergent edits, deletion versus change or spatial collisions. CLI conflicts exit with 2. restore publishes a new snapshot from an ancestor. Keep parent directories and external sources intact.
- `{"source":"Union","query":{"action":"seams","against":"Origin"}}` reads VOX boundaries. Roads require four clear voxels and a step of at most one, rivers intersect at the same level, terrain touches or steps by one. Lost contacts block publication. This checks classified border contacts only. Test end-to-end routes and flow direction separately.
- Publishing still validates the whole world, audits borders and writes complete snapshots including the GLB. Geometry, semantics and neighboring occupancy at roads invalidate index shards. Merge counters changed and indexChanged refer to the final reuse source. Use diff for overall changes.

`--projects` MCP

`voxelier_plan` → `voxelier_tasks` → `voxelier_prefab` → `voxelier_anchor` → `voxelier_place` → `voxelier_snap` → `voxelier_stitch` → `voxelier_route` → `voxelier_network` → `voxelier_nature` → `voxelier_compose` → `voxelier_validate_world` → `voxelier_overview` → `voxelier_export_world`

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

This configuration exposes 51 tools. Optional tone accepts warm or cool. The tool returns a PNG, scores, decisions and reviewHoldout, writing only the final VOX. If the held-out view regresses, inspect additional views with voxelier_preview. Export via voxelier_game with source, output, lod 0 and rig []. For full trial files see @ref vision_en . Missing weights cause check to exit nonzero while native tools remain available. Configs contain local absolute paths.

## Connect a client

```sh
voxelier scene examples/scenes/village.json village.vox
voxelier analyze village.vox
voxelier build examples/courtyard.nut courtyard.vox
voxelier mcp --root examples/scenes
```

The last command waits for newline-delimited JSON-RPC on standard input. Adapt both absolute paths in this example for clients using mcpServers. The core build exposes 29 tools. EVEngine builds add preview, lighting, sheets and refinement for 33 total. See @ref pro_en for mesh and PNG exceptions.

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

## Live Atlas

Prepare workspace/Union with atlas.json and regions. Build with EVEngine, glslc and a Vulkan 1.1 device.

```powershell
cmake --build build --config Release --target voxelier_live
New-Item -ItemType Directory -Force preview
Copy-Item examples/camera.json,examples/live.html preview
build/Release/voxelier_live.exe workspace preview --watch
```

Open preview/live.html. Edit atlas, eye and target in camera.json (Z up, voxel units). Watch checks both camera and manifest every 100 ms. Publish pages first and atomically replace atlas.json with updated hashes last. Without --watch, send one JSON camera per line and read one report plus preview/frame.png. Repeat settle=false requests until pending reaches zero. Watch repeats automatically.

Supply velocity in voxels per second and lookahead in seconds (default 0.8). Horizontal distance from target to tile controls radius and detail. At detail and twice detail, LOD combines 2×2 and 4×4 horizontal samples while retaining elevation. Predicted tiles outside the view only warm the cache. cpuBytes and gpuBytes each default to 64 MiB of resident mesh data. Near visible tiles have priority. Check limited for skipped tiles. Worker scratch, staging, fixed targets and driver overhead are separate. heapUsage is a driver estimate when available. Vulkan waits for uploads and readback before publishing the offscreen frame.

Keep the CLI and live binary together. With MCP --projects, call voxelier_live with source, camera and follow=true. Subsequent voxelier_revision or voxelier_atlas publications from this source advance the camera to the new revision and return a PNG. On previewError the revision already exists. Retry the preview alone.

For GPU CTest enable VOXELIER_TEST_GPU. Run `python tests/live_test.py build/Release/voxelier_live.exe workspace` with Saltwind Origin and Union to save a camera tour. With the MCP Python SDK installed run `python tests/live_mcp.py build/Release/voxelier.exe workspace` to exercise the buoy edit on a temporary copy of Origin.

## Shared editor

Use a full Atlas snapshot including manifest.json and assets. The compact live render pages alone lack object identities. Keep the Release CLI and voxelier_live together. A local session requires Python 3.12 and a Vulkan device.

```powershell
python tools/editor.py workspace Origin --voxelier build/Release/voxelier.exe --browser
```

For collaboration use the --projects MCP server instead of a separate editor process. Call voxelier_editor with {"action":"open","source":"Origin"} once. Give the local user the private loopback URL returned by that call. Anyone with that link on the same machine can publish changes. Closing the MCP transport ends the session. Reopen using the desired published name.

- Use WASD and Q/E to fly, Shift to accelerate, drag to look around and scroll to dolly. Click any view to pick the closest occupied voxel. Search names or prefab IDs and click a result to focus it.
- The mint box marks the selection. Orange covers the combined bounds of changed instances, including their previous positions. Frame changes centers the last edit. The two satellite views are perspective projections. They update periodically during flight and when movement stops.
- Publish move writes a new immutable revision for a standalone instance after validation. Existing names, invalid placements and stale sequence numbers are rejected. A previewError after publishing leaves the new revision intact.
- Use state for the current seq, search with query, and frames for three PNGs. Supply seq for locate with id, changes, camera with eye and target, pick with view, frame and normalized u,v from the top left, or move with selected id, at and fresh output. The editor follows successful voxelier_revision calls based on its current source in this same server. Unrelated branches remain independent.
- Each view owns a native process with separate mesh budgets. The editor retains the object manifest and caches prefab occupancy for picking. Rendering uses full detail within 460 units of the target. Browser updates are sampled PNGs.

On Windows with Edge, Playwright and the MCP SDK installed, run `python tests/editor_e2e.py build/Release/voxelier.exe workspace` from the repository. The test copies Saltwind Origin to temporary storage and writes screenshots into workspace.

### Gravity placement

Locate cargo0_266 in Saltwind. Enter release XYZ [245,391,40], keep the suggested copy name and click Preview drop from XYZ. Inspect the temporary scene from three views, then Confirm or Cancel. Clear the copy name to move a standalone object. Anchored instances require a copy. Publish move still uses direct coordinates.

For a read-only solution and Atlas patch run `python tools/placement.py workspace Origin cargo0_266 245 391 40 --copy Stack`. The editor additionally validates world geometry and seams before showing a draft.

After locate, pass the current seq to voxelier_editor. Inspect placement and the three PNGs. Use confirm or cancel with the latest seq. Camera changes are allowed during review. A publication advancing the shared base invalidates the draft.

```json
{"action":"drop","seq":2,"id":"cargo0_266","copy":"Stack","at":[245,391,40],"output":"CargoDrop"}
```

The object keeps its orientation and sweeps along negative Z to first contact. Each occupied voxel contributes equal mass. The projected center must lie strictly inside the convex hull of contact faces. Margin measures clearance to the closest hull edge in voxels. Contacts and footprint count supporting and occupied columns. Z=0 acts as the floor. Water and cloud supports are rejected by Atlas classification. This checks one body against static surroundings. Rolling, bounce, buoyancy and load transfer through the stack are outside the solver.

### Jolt batch placement

The EVEngine build uses eve_add_jolt to build its pinned double precision Jolt library. Keep voxelier_rigid beside the CLI and live renderer. Simulation works without a GPU. Start from the full Saltwind Origin with fresh output names.

```powershell
cmake --build build --config Release --target voxelier_rigid voxelier_live voxelier
python tools/dynamics.py workspace Origin examples/rigid_harbor.json --voxelier build/Release/voxelier.exe --trace trace.json --output Baked
python tools/rigid_replay.py workspace Origin trace.json examples/rigid_camera.json frames --voxelier build/Release/voxelier.exe
```

Omit --output for a dry run. In the shared editor open Jolt · Batch drop, load examples/rigid_harbor.json and click Simulate & preview. In an open voxelier_editor session use action simulate with current seq, a new output and the batch object. Review placement and the three PNGs. Call confirm or cancel with the returned seq. Locate Drop2 to edit it independently after publication. The editor saves the trace as rigid.json inside the new revision.

- area is [x,y,width,depth] up to 128×128. Leave clearance for rolling. library names the new prefab collection. Each of 1–64 bodies specifies a fresh id, an existing asset up to 24 cells per axis and integer at for its unrotated minimum corner. Release boxes must be disjoint.
- Optional velocity uses cells per second, spin uses radians per second, mass uses kilograms, friction sets the friction coefficient and bounce sets restitution. Each voxel spans 0.2 m. Gravity is 9.81 m/s² along negative Z. Jolt advances at 120 Hz with static merged boxes and convex dynamic hulls. Water and clouds provide no support. Buoyancy is outside this model.
- Leaving the local area, failing to sleep within 20 seconds or failing contact and stability checks prevents publication. Replay samples continuous poses at 10 Hz plus the final step. Each pose contains XYZ and quaternion XYZW. Baking resamples RGB voxels into individual prefabs with orientation applied. See phase for quarter-cell sampling shifts and adjustment for integer offsets up to two cells per axis. Source anchors and special materials are not transferred.
- With the MCP SDK, Playwright and Edge installed, run python tests/editor_e2e.py build/Release/voxelier.exe workspace --rigid for the shared workflow and independent edit regression.

### Procedural physics scenes

Start from a complete Saltwind Origin. The first command places a standalone guild house in a new snapshot. Skip it if GuildQuay is already present.

```powershell
python tools/world.py workspace --revision examples/quay_house.json --voxelier build/Release/voxelier.exe
python tools/dynamics.py workspace GuildQuay examples/harbor_effects.json --voxelier build/Release/voxelier.exe --output After --trace trace.json
python tools/rigid_replay.py workspace GuildQuay trace.json examples/effects_camera.json frames --voxelier build/Release/voxelier.exe
```

Open GuildQuay and load harbor_effects.json in the Jolt panel. For MCP pass the JSON object as batch with simulate. Use action effect with current seq and id House, Freight, Timber or Stones to inspect a group. Omit id for the overview. Review placement.removed and group members before confirm or cancel.

- Specify either effects or bodies. All groups share the same Jolt simulation and the 64-body limit. Supply area and library as above. The seed and group id determine release variations. Instance names use the group id, underscore and index.
- rubble pours two streams of stones, cargo drops stacked rows and logs scatters spinning timber. Each group takes id, kind, asset, integer release at and count. Strength scales initial velocities and must be positive and at most 3.
- collapse replaces a standalone target with pieces in the new snapshot. Pass asset and at instead to instantiate a temporary building. The chunk limit defaults to 12 voxels per axis. Lower fragments receive a stronger outward velocity. The final top must fall by at least 15% of the initial height. This is pre-fractured rigid geometry without stress or material failure analysis.
- attempts defaults to 1 and accepts up to 8. Sleep timeout, boundary escape, unstable baking or insufficient collapse can trigger a retry with the next seed. Inspect placement.seed and retries. Four cells above road boundary treads remain clear. Publication still audits all seams. Replay against the source snapshot.
- With Origin and GuildQuay available run python tests/editor_e2e.py build/Release/voxelier.exe workspace --effects to test group previews, publication and an independent timber edit.

## Point damage and load paths

Start from the medieval harbor Origin. Compare break_panel.json with a fresh output name. The last command requires Edge, Playwright and MCP.

```powershell
$cli = "build/Release/voxelier.exe"
python tools/world.py workspace --revision examples/quay_structure.json --voxelier $cli
python tools/dynamics.py workspace TimberQuay examples/break_column.json --voxelier $cli --output Broken --trace chain.json
python tools/rigid_replay.py workspace TimberQuay chain.json examples/structure_camera.json frames --voxelier $cli
python tests/editor_e2e.py $cli workspace --structure
```

Use the picked world cell from voxelier_editor pick as batch.structure.hit or check Use picked voxel to override the JSON point. Run simulate, inspect placement.structure, focus with effect by member ID, then confirm or cancel. The source remains intact.

- Map 1–64 standalone instance IDs in members to role (column, wall, beam, roof), weight (default voxel count) and capacity (default 1e9). Limit each axis to 24 cells and the batch to 64 fragments. Unlisted objects remain fixed.
- A sphere of radius 0–32 removes intersecting cells and retires each touched member from the bearing graph. Model independently breakable wall sections separately. Whole-member erasure, misses, initial instability and cyclic contacts are rejected.
- Vertical reactions follow contact area. The resultant load center must stay inside the support hull. Inspect supports, baseline, load, lost, reason and wave. Set delay to 1–120 ticks at 120 Hz (default 18), horizontal direction and ejection strength in (0,2].
- Failure waves are computed before Jolt handles timed release, collisions and settling. Overload crushes the bottom course. Secondary damage is off by default.

### Collision feedback across structures

Start with TimberQuay and rebuild voxelier_rigid.

```powershell
python tools/world.py workspace --revision examples/quay_booth.json --voxelier $cli
python tools/dynamics.py workspace QuayBooth examples/chain_booth.json --voxelier $cli --output BoothAfter --trace BoothTrace.json
python tests/editor_e2e.py $cli workspace --feedback
```

Include neighboring structures in members and set impactLimit (1e-6 to 1e9 N·s) on vulnerable members. At contact onset Jolt estimates the normal impulse per manifold. Crossing the threshold releases the member, transfers approximate normal velocity to the struck fragment and redistributes loads within the same simulation. Already scheduled failures remain committed. Simultaneous contacts can affect estimates. No material stress or accumulated fatigue is modeled.

Inspect tick, striker, impulse and peakImpulse in placement.structure. Compare Stand.impactLimit of 4 and 4000 with identical seed. The 64 body budget includes held members. Vulnerable members use chunks up to three cells per axis. Surviving instances are preserved.
