# Multi-view reconstruction and external generation {#views_en}

## Registered inputs

```sh
voxelier build examples/scout.nut scout.vox
voxelier project scout.vox front.png front color
voxelier project scout.vox front-depth.png front depth
voxelier cutout photo.png clean.png 32
voxelier reconstruct views.json model.vox
voxelier compare model.vox views.json
voxelier correct model.vox views.json adjusted.vox
```

These are independent examples. Supply photo.png only for cutout. Repeat project for each needed direction or provide your own registered images. Use examples/views.json as a six-view template. Keep images beside the plan using simple filenames. The CLI takes a plan path. MCP takes the plan object inline.

```json
{
  "size": [9,7,16],
  "colors": 64,
  "views": {
    "front": {"image":"front.png","depth":"front-depth.png"},
    "right": {"image":"right.png"},
    "back": {"image":"back.png"}
  }
}
```

Use at least two perpendicular directions. Each axis supports 1–256 cells, with 1048576 occupied cells total. Colors default to 255. Preserve the full orthographic canvas and mirror opposite margins. Screen right is +X for front, -X for back, +Y for right and -Y for left. All four have +Z up. Top and bottom have +Y up and screen right +X and -X respectively.

Project writes one pixel per cell. Inputs are resampled by nearest neighbor. Alpha below 128 means empty. A depth map must match its image dimensions. Its red channel increases linearly from 0 near to 255 far. Transparent depth pixels are unconstrained. Prefer lossless PNG.

Set tolerance from 0 to 255 per view or use cutout. A corner medoid estimates a uniform background. Edge-connected pixels within the RGB distance threshold are removed. Existing transparency at any corner skips removal.

## Review and correction

Intersect silhouettes and carve space in front of measured surfaces. Prefer colors sampled near measured surfaces. Hidden cavities and interior colors remain ambiguous. Compare reports silhouette IoU, missing and extra pixels, depth mismatches and top-left-origin error bounds. Agreement counts foreground matches satisfying known depth divided by the total foreground union over all views. Color is excluded.

Correct requires the same canvas, removes contradicted cells and adds missing ray support and depth surfaces with the nearest used palette color. Other cells and materials remain intact. Outputs never overwrite existing files. Lower agreement is rejected. Review residuals and renders before accepting geometry.

MCP tools are voxelier_project (source, output, axis, channel), voxelier_cutout (source, output, tolerance), voxelier_reconstruct (plan, output), voxelier_compare (source, plan) and voxelier_correct (source, plan, output). PNGs up to 512 KiB from project and cutout are returned inline as well.

## Optional generation adapter

Install Python 3 and Pillow. Supply an even square sheet in a 2 by 2 grid, front and right above back and left. Use aligned orthographic views without text or dividers. Put voxelier on PATH or specify --voxelier.

```sh
python tools/generate_views.py --sheet sheet.png --edge 64 --tolerance 32 new_project
```

Only explicit --endpoint makes a network request. Replace --sheet sheet.png with --endpoint URL --model MODEL --prompt TEXT. The adapter sends text plus n=1, size=1024x1024 and response_format=b64_json. It expects data[0].b64_json. Set VOXELIER_IMAGE_KEY for optional Bearer auth. HTTPS or loopback HTTP only, no redirects. Provider charges may apply. Use --prepare-only to review generated inputs before reconstruction.
