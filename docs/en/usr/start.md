# Your first model {#user_en}

Run from the repository root with a single-configuration generator.

```sh
cmake -S . -B build/core -DVOXELIER_WITH_EVENGINE=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build build/core
./build/core/voxelier build examples/cabin.txt cabin.vox
./build/core/voxelier inspect cabin.vox
```

Both commands report size [24,20,20], 3426 occupied cells and 9 used indices as JSON. Choose a new output path for each build. Processing errors exit 1 and usage errors exit 2.

Use one command per line and # for whole-line comments. Coordinates start at zero with Z up.
- size X Y Z selects dimensions from 1 to 256.
- color I RRGGBB defines a hexadecimal colour for index 1–255.
- box X Y Z X2 Y2 Z2 I paints an inclusive range. Later operations win.

Edit colours 4 and 5 to recolour the roof. The reader accepts one VOX 150 model with SIZE, XYZI and RGBA in that order. Extra chunks and implicit palettes are rejected. The limits are 1048576 occupied cells and 4194304 writes.

The engine build adds voxelier surface cabin.vox cabin.obj for uncoloured, Z-up exposed quads using EVEngine face decoding.
