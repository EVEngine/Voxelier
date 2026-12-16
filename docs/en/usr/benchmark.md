# AI creation benchmark v1 {#benchmark_en}

```sh
voxelier author benchmark/v1/courier.png robot.vox character 48
voxelier part robot.vox head.vox character head
voxelier game robot.vox robot.glb 0
python tools/benchmark.py --voxelier ./voxelier --output run1
```

## Render feedback

```sh
voxelier iterate benchmark/v1/courier.png fitted.vox character 48 6
python tools/benchmark.py --voxelier ./voxelier --steps 6 --output fitted-run
```

Call voxelier_iterate with the author arguments and steps from 1 to 6. Each call starts from the source sheet. Inspect feedback.before, after and trials. Candidates in order are conflicting convex corner removal, neighbor-compatible corner removal, palette fitting and single-view palette fitting. The first accepted candidate starts the next pass. Stop when none improves. Count changes only for accepted trials.

Four orthographic depth buffers identify visible cells. rgbMAE averages the four mean absolute RGB channel errors on shared foreground, using unlit colors from 0 to 255. Every view must hold or improve and the mean must decrease. Geometry proposals must preserve all silhouettes and yield one grounded component. This preserves existing outline errors too. Path-traced previews are separate. Fitting error on the input views cannot establish hidden geometry or material accuracy. A known chamfered solid in tests/views.py checks exact occupancy independently.

## Inputs and evaluation

Use a fresh destination and substitute your executable path. MCP uses voxelier_author (source, output, category, edge) then voxelier_part (source, output, category, label). Pick a key from parts. Coordinates are retained. Left is screen left in the front view.

Supply an even-sized 2×2 orthographic sheet in front, right, back, left reading order. Leave plain margins and avoid text and shadows. Choose character, building, plant or prop and a longest edge of 16–96 cells. Pass --category to tools/generate_views.py to opt into this path. See @ref views_en for strict reconstruction.

Each tile is segmented against its perimeter, cropped and registered by relative height. Back and left are mirrored. Nearby support permits inferred pixels. Nearest side colors are quantized to 32 entries. Inspect inferredPixels and fallbackVoxels. Parts and materials are position and color heuristics. Review emission, metal, thin openings, white on white and hidden concavities manually.

benchmark/v1/manifest.json pins four built-in image_gen outputs, prompts, hashes, criteria and sparse manual probes. Model revision unavailable. Offline runs reuse images at edges 32, 48 and 64. Front probes use fractional x and height from the lower left of the crop and the nearest occupied cell. Each case checks four labels and selected material types.

meanIoU averages four registered silhouette reprojections. viewIoU takes the worst view. rawOppositeIoU and oppositeIoU take the worse opposite pair before and after registration. These measure consistency without 3D ground truth. Inspect the chimney conflict, fused foliage and handle opening separately.

Use --render --device gpu for path-traced previews at 48. CTest uses --check for temporary runs with negative tests, image integrity, determinism, disjoint lossless part coverage and GLB triangle accounting. --strict exits 2 on quality flags. Initial review cases include the courier eye at 48 and lodge window at 32 and 48.
