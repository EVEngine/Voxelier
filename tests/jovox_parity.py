"""Offline CPU oracle for a single-sample JoVox trace. Not used by the plugin."""

import argparse
import sys
import os
import types
import json
import math
from pathlib import Path
import torch
import torch.nn.functional as F
import numpy as np
from safetensors.torch import load_file

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--jovox", required=True, type=Path)
parser.add_argument("--weights", required=True, type=Path)
parser.add_argument("--trace", required=True, type=Path)
parser.add_argument("--bf16", action="store_true")
parser.add_argument("steps", nargs="*", default=["1", "40", "80"])
args = parser.parse_args()
sys.path.insert(0, str(args.jovox.resolve()))
os.environ.setdefault("SPARSE_CONV_BACKEND", "none")
from voxelgen.network.backbone import HierVoxelFlow


# Single sample, CPU SDPA in place of CUDA FlashAttention. All upstream
# feature reshapes, normalizations, RoPE, blocks and heads remain active.
def attention(q, k, v):
    return F.scaled_dot_product_attention(
        q.transpose(0, 1), k.transpose(0, 1), v.transpose(0, 1)
    ).transpose(0, 1)


sys.modules["flash_attn"] = types.SimpleNamespace(
    flash_attn_varlen_qkvpacked_func=lambda qkv, *args: attention(*qkv.unbind(1)),
    flash_attn_varlen_func=lambda q, k, v, *args: attention(q, k, v),
)
build = HierVoxelFlow._build_rope_unified
HierVoxelFlow._build_rope_unified = lambda self: None
with torch.device("meta"):
    model = HierVoxelFlow(
        model_channels=1536,
        cond_channels=1024,
        num_blocks=30,
        num_heads=12,
        use_checkpoint=False,
        point_embed_freqs=10,
        num_levels=2,
    )
model._bit_shifts = torch.arange(8)
model.point_embed.freqs = 2 * math.pi * 2 ** torch.arange(10, dtype=torch.float32)
HierVoxelFlow._build_rope_unified = build
build(model)
state = load_file(str(args.weights))
prefix = "sparse_structure_flow_model."
model.load_state_dict(
    {k[len(prefix) :]: v for k, v in state.items() if k.startswith(prefix)},
    strict=True,
    assign=True,
)
model.dtype = torch.float32
if args.bf16:
    model.convert_to(torch.bfloat16)
model.eval()
root = args.trace
with torch.inference_mode():
    for step in args.steps:
        data = json.loads((root / (step + ".json")).read_text())
        tokens = data["tokens"]
        coords = torch.tensor([[0] + t["xyz"] for t in tokens], dtype=torch.int32)
        slots = torch.tensor([t["slots"] for t in tokens])
        ratios = torch.tensor([data["ratios"]])
        levels = torch.tensor([t["level"] for t in tokens])
        cond = torch.from_numpy(
            np.fromfile(root / "1.context.f32", dtype="<f4").reshape(1, -1, 1024)
        )
        predictions = {}
        for key, ctx in [("pos", cond), ("neg", torch.zeros_like(cond))]:
            result = model(coords, slots, ratios, levels, ctx).float().numpy()
            native = np.fromfile(
                root / (step + "." + key + ".f32"), dtype="<f4"
            ).reshape(result.shape)
            predictions[key] = (result, native)
        predictions["cfg"] = tuple(
            n + data.get("guidance", 1.5) * (p - n)
            for p, n in zip(predictions["pos"], predictions["neg"])
        )
        for key, (a, b) in predictions.items():
            d = a - b
            if not np.isfinite(d).all() or (
                not args.bf16
                and (np.abs(d).max() > 1e-3 or np.any(a.argmax(-1) != b.argmax(-1)))
            ):
                raise AssertionError(
                    f"step {step}: {key} logits outside FP32 parity tolerance"
                )
            print(
                step,
                key,
                "max",
                np.abs(d).max(),
                "rms",
                np.sqrt(np.mean(d * d)),
                "cos",
                np.vdot(a.astype("d"), b.astype("d"))
                / (np.linalg.norm(a.astype("d")) * np.linalg.norm(b.astype("d"))),
                "disagree",
                np.sum(a.argmax(-1) != b.argmax(-1)),
                "slots",
                a.shape[0] * 8,
                flush=True,
            )
        for i, key in enumerate(["upstream", "native"]):
            delta = predictions["pos"][i] - predictions["neg"][i]
            print(
                step,
                key,
                "cond-zero rms",
                np.sqrt(np.mean(delta * delta)),
                "max",
                np.abs(delta).max(),
                flush=True,
            )
