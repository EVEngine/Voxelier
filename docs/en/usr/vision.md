# Visual model and art direction {#vision_en}

```sh
python -m pip install -r tools/requirements-vision.txt
python tools/fetch_clip.py clip32
python tools/vision.py --model clip32 --voxelier ./voxelier --category character --goal "a voxel robot with luminous eyes" --edge 48 benchmark/v1/courier.png robot-run
python tools/benchmark.py --vision clip32 --voxelier ./voxelier --steps 6 --output directed
python tests/vision.py
```

Use an isolated Python 3.12 environment, a renderer-enabled executable and fresh output directories. Download the pinned quantized Xenova/clip-vit-base-patch32 from https://huggingface.co/Xenova/clip-vit-base-patch32 once. The scripts verify three hashes and infer locally via ONNX Runtime CPU. Weights are separate. No images are sent to a service.

The CLI emits JSON and writes vision/vision.json, model.vox and model.glb. Supply an English goal and a category. Use --rounds 1 to 3 (default 2). Optional --tone warm or --tone cool excludes opposite shifts within the existing palette. Inspect rejected trials and retain initial.vox.

The four reference features provide a category ranking and a reference similarity constraint. Native part proposals are projected on their most visible side. CLIP ranks the isolated crops against the goal and part names. Common text bias is removed across proposals and left/right merged. Predictions do not replace the original partition. At least three of four signed rays must agree on a hidden label to support boundary recesses. Other edits fill light gaps and shift same-material colors. Cuts preserve the four silhouettes and one grounded component, removing at most 2 percent.

Mean goal cosine on front and three-quarter must increase by over 0.0002 with reference cosine at most 0.005 below baseline. The iso view is held out. Scores are proxies. The masked surface audit compares with the native labels, without true interior annotations. fittedMAE precedes the artistic edits.

Use @ref benchmark_en with fixed goals in tools/vision_goals.json. clipPartHits measures centered predictions on initial proposals. hits measures the native rules on the final model. The category ranking is independent of the supplied category. Two runs must reproduce identical decisions and models.
