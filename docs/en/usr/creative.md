# References and feedback {#creative_en}

## Moth study

Choose fresh filenames. The engine build provides sprite and refine. Core users can supply their own PNG or JPEG. Model inputs accept a single VOX or scene JSON. Preserve editable projects separately. Styling and refinement write new flattened VOX assets.

```sh
voxelier build examples/moth.nut moth.vox
voxelier sprite moth.vox front.png front 256
voxelier reference front.png volume.vox 64 14 round 16
voxelier style volume.vox lilac.vox orchid
voxelier score lilac.vox
voxelier refine lilac.vox tuned.vox three-quarter 4
voxelier build examples/scout.nut scout.vox
voxelier style scout.vox transferred.vox front.png
voxelier autorig scout.vox auto.json
voxelier game scout.vox actor.glb 0 auto.json
```

## Image and color

Sprite renders a transparent PNG with edge 16–512. Reference crops transparent margins and resamples nearest pixel centers to a longest axis of 2–256 cells. Alpha below 128 is empty. JPEG backgrounds remain visible. The image maps to XZ, with depth 1–256 along Y, up to 1048576 cells and 1–255 colors.

Flat extrudes uniformly. Relief uses image luminance and a flat back. Round inflates the silhouette according to distance from its edge. Hidden geometry cannot be inferred reliably from a single view.

Style accepts auto for luminance and saturation adjustment, or ember, lagoon, orchid, frost and forest for tonal presets. An image filename extracts up to 12 representative colors. Presets and image palettes map by luminance order. Existing material slots are protected.

## Symmetry and rigging

Use symmetry(mask) in Squirrel or JSON edits to reflect new brushes around the active selection center. Add X=1, Y=2 and Z=4. Zero disables symmetry. Combine reflected brushes before Boolean operations. Transforms and palette edits are unaffected.

Autorig expects an upright biped facing negative Y with separated legs and arms close to the torso. It finds the bridge between legs, estimates shoulder width and assigns body, head and limbs to six bones. Review the boxes and pivots before using the included one-second cyclic rotation clip. Skirts, capes and unusual proportions can require manual rigs. See @ref game_en for the format.

## Diagnostics

Score allocates 25 points to grounding, 35 to floating islands, 15 to singletons and 25 to palette luminance range. X symmetry is reported separately. Suspended and monochrome assets can be intentional.

Refine supports up to 262144 occupied cells and 1–6 rounds. Each compares up to three brightness and contrast candidates using 128px transparent CPU renders in one fixed view. Foreground luminance targets mean 0.53 and standard deviation 0.22, penalizing values below 0.04 or above 0.96. Stop when no improvement is found. Results include before, after and trials. Geometry and material slots stay unchanged. This measures tonal distribution in one view and does not judge artistic preference.

## MCP arguments

- voxelier_reference takes source, resolution, depth, mode, colors and output.
- voxelier_style takes source, style and output.
- voxelier_autorig takes source and output. Pass the returned rig to voxelier_game.
- voxelier_score takes source.
- voxelier_refine takes source, view, steps and output and returns a final preview.

Use simple filenames inside the project root. No remote inference or model weights are needed.
