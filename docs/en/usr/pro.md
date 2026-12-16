# Professional voxel art {#pro_en}

Use fresh outputs from the repository root. The engine build provides render and sheet. Open examples/player.html after generating examples/ranger.png.

```sh
voxelier build examples/highlands.nut highlands.vox
voxelier render highlands.vox --output hills.png --renderer pathtrace --fog 0.0015 --warmth 0.24 --azimuth 15
voxelier voxelize examples/gem.obj gem.vox 64 solid
voxelier call voxelier_process examples/jade.json
voxelier animate examples/walk.json walk.vox
voxelier extract walk.vox 3 pose.vox
voxelier sheet examples/walk.json examples/ranger.png three-quarter 256 4
```

## Static meshes

Voxelize fits the longest dimension to 2–100 cells. Surface mode tests triangle and box intersection. Solid mode flood fills exterior empty space with six-neighbor adjacency and assigns enclosed cells the first color. Open shells may leak and closed cavities fill. Use trusted local files up to 32 MiB and 500000 triangles. Reduce resolution for complex assets.

OBJ assumes Z up, accepts negative indices and triangulates convex polygons as fans with one default color. glTF and GLB apply active scene transforms, convert Y up to Z up and read up to 255 base colors. Use uncompressed triangles with dense accessors and embedded buffers or simple sibling .bin filenames, up to 64 MiB of buffers. Bake skinning, morphs and instancing first. UV textures and MTL files are not sampled.

## Art commands

```js
size(64,64,40);
vx.palette();
ramp(21,30,0x284f53,0xc8d881);
terrain(21,30,23,72,20);
select(0,0,0,63,63,3);
texture(8,10,8,45);
all();
stroke(20,24,2,32,24,28,6,13);
mode(SUBTRACT);
stroke(21,18,16,32,32,16,3,13);
mode(UNION);
smooth(1);
quantize(12);
```

Use palette for ramp and dielectric. Place other brushes in edits. Squirrel accepts each directly.

- stroke(x,y,z,X,Y,Z,r,id) draws a capsule using the active selection and CSG mode. Radius is 1–32.
- smooth(n) simultaneously removes cells with fewer than three neighbors and fills gaps with four or more. erode(n,min) removes cells below a threshold of 1–6. Each accepts 1–8 iterations.
- terrain(first,last,scale,seed,height) builds selected columns using three noise octaves. texture(first,last,scale,seed) recolors existing cells in 3D. Scale is 1–256 and seed is 0–65535.
- ramp(first,last,rgbA,rgbB) interpolates squared channels. dielectric(id,roughness,ior100) takes roughness 0–100 and a refractive index times 100 in 100–250. quantize(n) reduces the full palette by usage while keeping material slots.
- See voxelier_catalog for tower, rock, island, ranger, cart and crystal parameters.

CPU and Vulkan support exponential fog density and warm sky blend with --fog and --warmth from 0 to 1. Rotate the sun with --azimuth in degrees from -360 to 360. Glass casts approximate straight transmitted shadows. Metal reflectance varies with view angle.

## Animation and MCP

See examples/walk.json. Supply a scene, fps from 1 to 60 and frames as 1–64 independent scene merge patches. Optional tracks map instance names to sorted [frame,x,y,z,turns] keys starting at zero. Translation interpolates linearly to whole cells. Rotation holds until the next key. Frame patches apply last and may change generator args, edits or layers.

Use a common canvas, palette and materials with up to 1048576 cells across all frames. Multi-frame VOX PACK stores ordered models. Keep JSON for timing and tracks. Sheet renders transparent row-major tiles with one shared camera. Tile size is 16–512 pixels. Maximum edge is 8192 and maximum area is 16777216 pixels.

- voxelier_voxelize takes source, resolution, fill and output.
- voxelier_process takes source, program and output. Program fields are palette, edits and colors for final quantization. See examples/jade.json.
- voxelier_animate takes an inline clip and output. voxelier_sheet additionally requires view, size and columns.
- voxelier_render takes source, view, light and output. Set fog, warmth, azimuth, sun and sky in light. It saves and returns a 320px CPU path-traced PNG. Use the render command for larger images or Vulkan.
