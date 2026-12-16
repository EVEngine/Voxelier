# Build an emissive lighthouse {#user_en}

With CMake 3.24+, C++20 and a single-config generator run

```sh
cmake -S . -B build/core -DVOXELIER_WITH_EVENGINE=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build build/core
./build/core/voxelier build examples/beacon.nut day.vox
./build/core/voxelier edit day.vox examples/night.nut night.vox
./build/core/voxelier inspect night.vox
```

Use fresh output paths. Expect 64 × 64 × 64, 23135 occupied cells, 12 used indices and 594 emissive cells at night. Success prints JSON. Processing errors exit 1 and usage errors exit 2.

## Squirrel API

Supply trusted UTF-8 Squirrel 3.1 code up to 1 MiB. Each run gets a fresh VM without standard IO or process libraries. There is no CPU or memory sandbox. Isolate untrusted workloads externally.

Use integer arguments and zero-based inclusive Z-up coordinates. Axis constants are X, Y and Z. Start a build with size once. An edit inherits its input model.

| Call | Semantics |
| --- | --- |
| size(x,y,z) | 1–256 per axis, at most 1048576 occupied cells |
| color(id,rgb) | 1–255 and 0xRRGGBB |
| box(x,y,z,x2,y2,z2,id) | Solid box, equal ends draw a point |
| sphere(x,y,z,r,id) / ellipsoid(x,y,z,rx,ry,rz,id) | Centre and positive radii |
| cylinder(x,y,z,r,h,id) / cone(x,y,z,r,h,id) | Base centre, radius and height along positive Z |
| line(x,y,z,x2,y2,z2,id) | Single-cell line |
| curve(x0,y0,z0,x1,y1,z1,x2,y2,z2,x3,y3,z3,id) | Cubic Bezier through endpoint pair with two interior controls |
| mode(UNION / SUBTRACT / INTERSECT) | Sticky operation. Union overwrites, intersection retains existing colours. All brushes require defined IDs |
| select(x,y,z,x2,y2,z2) / all() | Set selection or reset. Primitives must fit the canvas |
| clear() / paint(id) | Remove selected cells or recolour them |
| mirror(axis,copy) | Reflect about selection centre, 1 copies and 0 moves |
| rotate(axis,turns) | Right-handed quarter turns about selection centre. Odd turns require a square plane |
| extrude(axis,distance) | Signed distance. Can extend outside selection, never outside canvas. Existing cells win |
| gradient(axis,first,last) | Map selection positions to a predeclared range of indices |
| shade(id) / outline(id) | Recolour upward faces or expand one six-neighbour shell inside selection |
| emit(id,strength,power) | Global material by index. Strength 1–100 and power 0–4. Strength zero clears that material |
| quantize(n) | Global weighted median cut, up to n colours. Renumbers IDs and reserves material slots, failing if insufficient |

## Interchange

Read VOX 150/200 with default or explicit palettes. Write VOX 150. Use inspect then extract scene.vox 0 part.vox for a zero-based local model. Extraction retains MATL and colours but drops scene transforms, instances, layers, display order and cameras. Direct editing rejects side metadata.
Use pack pair.vox a.vox b.vox with identical palettes and materials. Limit 256 models, 1048576 total cells and 64 MiB of MAIN content.
Engine builds also offer surface input.vox output.obj for uncoloured exposed faces without emission. Legacy text recipes remain supported, see examples/cabin.txt.
