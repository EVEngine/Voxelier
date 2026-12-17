"""Optional offline CLIP art direction for Voxelier. No network during inference."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps
from tokenizers import Tokenizer

from benchmark import cells, check, save

REV = "6b7c523703ae26e39be4b03774966f8571c7f523"
FILES = {
    "text_model_quantized.onnx": "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
    "vision_model_quantized.onnx": "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
    "tokenizer.json": "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd",
}
# Class vocabulary is independent of benchmark point annotations.
SUBJECTS = {"character": "a character or robot", "prop": "a handheld object or lantern",
            "plant": "a potted plant", "building": "a house or building"}
NAMES = {"head": "face and head", "body": "torso and chest", "arm": "arm and hand",
         "foot": "foot or boot", "roof": "sloped roof", "walls": "exterior wall",
         "base": "bottom base", "window": "lit window", "door": "entrance door",
         "chimney": "chimney", "stem": "branch or stem", "leaves": "green leaves",
         "flowers": "flower petals", "pot": "flowerpot", "handle": "loop handle",
         "frame": "metal frame", "light": "glowing light bulb", "cap": "top lid"}


def canonical(label):
    return label.replace("left", "").replace("right", "").lower()


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


class Clip:
    def __init__(self, folder):
        for name, expected in FILES.items():
            with (folder/name).open("rb") as f:
                check(hashlib.file_digest(f, "sha256").hexdigest() == expected, name)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        def session(name):
            return ort.InferenceSession(str(folder/(name+"_model_quantized.onnx")),
                                        options, providers=["CPUExecutionProvider"])
        self.vision, self.language = session("vision"), session("text")
        self.tokens = Tokenizer.from_file(str(folder/"tokenizer.json"))
        self.tokens.enable_truncation(max_length=77)
        self.cache = {}

    def text(self, prompts):
        vectors = []
        for prompt in prompts:
            if prompt not in self.cache:
                ids = self.tokens.encode(prompt).ids
                check(ids[0] == 49406 and ids[-1] == 49407, "CLIP special tokens")
                x = np.array([ids], dtype=np.int64)
                self.cache[prompt] = unit(self.language.run(None, {"input_ids": x})[0])[0]
            vectors.append(self.cache[prompt])
        return np.stack(vectors)

    def image(self, image):
        # Single-item batches avoid dynamic quantization depending on other candidates.
        im = ImageOps.fit(image.convert("RGB"), (224, 224), method=Image.Resampling.BICUBIC)
        a = np.asarray(im, dtype=np.float32)/255
        a = (a - [0.48145466, 0.4578275, 0.40821073])/[0.26862954, 0.26130258, 0.27577711]
        x = a.transpose(2, 0, 1)[None].astype(np.float32)
        return unit(self.vision.run(None, {"pixel_values": x})[0])[0]


def rank(labels, scores):
    return {k: float(v) for k, v in sorted(zip(labels, scores), key=lambda p: -p[1])}


def rays(model):
    # Original world coordinates, sorted front/back and left/right.
    ends = [{}, {}, {}, {}]
    for p in model:
        for axis in (0, 1):
            key = (p[1-axis], p[2])
            for sign, view in ((1, ends[axis*2]), (-1, ends[axis*2+1])):
                if key not in view or sign*p[axis] < sign*view[key][axis]:
                    view[key] = p
    return ends


def infer(model, labels):
    from collections import Counter
    ends = rays(model)
    visible = set().union(*(set(v.values()) for v in ends))
    hidden = {}
    for p in model.keys()-visible:
        votes = [labels[view[p[1-i//2], p[2]]] for i, view in enumerate(ends)]
        name, n = Counter(votes).most_common(1)[0]
        if n >= 3:
            hidden[p] = name
    return ends, hidden, len(model)-len(visible)


def occlusion_audit(ends, labels):
    # Hide each visible surface voxel from every camera that saw it.
    # Score only predictions with three remaining votes. Reference is
    # the native partition, not manually annotated interior geometry.
    from collections import Counter
    visible = set().union(*(set(v.values()) for v in ends))
    eligible = predicted = hits = 0
    for p in visible:
        others = {view[p[1-i//2],p[2]] for i,view in enumerate(ends)} - {p}
        if len(others) < 3:
            continue
        eligible += 1
        label, votes = Counter(labels[q] for q in others).most_common(1)[0]
        if votes >= 3:
            predicted += 1
            hits += label == labels[p]
    return dict(eligible=eligible, predicted=predicted, hits=hits)


def write_model(data, path, model):
    # Only called on our own single-model iterate output. Preserve palette and MATL.
    pos = 20
    while data[pos:pos+4] != b"XYZI":
        length, child = struct.unpack_from("<II", data, pos+4)
        pos += 12 + length + child
    size = struct.unpack_from("<I", data, pos+4)[0]
    payload = b"".join(bytes((*p, c)) for p, c in model.items())
    changed = bytearray(data[:pos]+struct.pack("<4sIII", b"XYZI", len(payload)+4, 0, len(model))
                        +payload+data[pos+12+size:])
    struct.pack_into("<I", changed, 16, len(changed)-20)
    path.write_bytes(changed)


def regions(clip, model, labels, materials, size, goal):
    # Crop visible proposals with context. Identity comes from CLIP ranking, not the proposal ID.
    w, d, h = size
    categories = sorted({canonical(k) for k in labels.values()})
    text = clip.text(["a voxel art "+NAMES[k] for k in categories])
    result = {}
    frames = []
    for i, view in enumerate(rays(model)):
        canvas = np.full((h, d if i < 2 else w, 3), 255, np.uint8)
        masks = {}
        for (u, z), p in view.items():
            x = canvas.shape[1]-1-u if i in (0, 3) else u
            canvas[h-1-z, x] = materials[model[p]]["rgb"]
            masks.setdefault(labels[p], []).append((x, h-1-z))
        frames.append((canvas, masks))
    for label in sorted(set(labels.values())):
        canvas, masks = max(frames, key=lambda f: len(f[1].get(label, [])))
        if label not in masks:
            continue
        points = np.array(masks[label])
        x, y = points.mean(axis=0).round().astype(int)
        radius = max(3, int(np.abs(points-[x,y]).max())+2)
        tile = np.full((radius*2+1, radius*2+1, 3), 255, np.uint8)
        yy, xx = points[:,1], points[:,0]
        tile[yy-y+radius, xx-x+radius] = canvas[yy,xx]
        vector = clip.image(Image.fromarray(tile))
        scores = rank(categories, text@vector)
        result[label] = dict(prediction=next(iter(scores)), scores=scores,
                             goal=float(goal@vector), pixels=len(points))
    # Remove the common text bias across crops, e.g. a frequent "head"
    # response for every robot crop. Retain raw cosines for auditing.
    if len(result) > 1:
        bias = {k: float(np.mean([r["scores"][k] for r in result.values()])) for k in categories}
        for r in result.values():
            r["rawPrediction"] = r["prediction"]
            r["prediction"] = max(categories, key=lambda k: r["scores"][k]-bias[k])
    return result

def proposals(model, labels, ends, hidden, materials, priority):
    emits = {i for i, m in materials.items() if m["type"] == "emit"}
    visible = set().union(*(set(v.values()) for v in ends))
    # Grow coherent light surfaces into adjacent gaps, never invent a new emitter.
    if emits:
        glow = model.copy()
        for view in ends:
            for (x, z), p in view.items():
                if model[p] in emits:
                    continue
                nearby = [model[q] for u in range(x-1,x+2) for v in range(z-1,z+2)
                          if (q := view.get((u,v))) and model[q] in emits
                          and max(abs(a-b) for a,b in zip(p,q)) <= 2]
                if len(nearby) >= 3:
                    glow[p] = max(nearby, key=nearby.count)
        yield "light-fill", glow
    # Give the most goal-relevant part a recessed border where solid backing
    # is supported by three or more surface votes.
    for name in priority[:2]:
        cut = model.copy()
        for i, view in enumerate(ends):
            for (u,z), p in view.items():
                if labels[p] == name or model[p] in emits:
                    continue
                if not any(labels.get(view.get(key)) == name for key in
                           ((u-1,z),(u+1,z),(u,z-1),(u,z+1))):
                    continue
                inner = list(p)
                inner[i//2] += 1 if i%2 == 0 else -1
                inner = tuple(inner)
                if hidden.get(inner) == labels[p] and inner not in visible:
                    cut.pop(p, None)
                    cut[inner] = model[p]
        yield "recess-"+name, cut
    # Use only existing palette entries of the same material class.
    available = sorted(set(model.values()))
    for name in priority[:2]:
        for strength in (1, -1):
            shifted = model.copy()
            for k, mat in materials.items():
                rgb = np.array(mat["rgb"])
                target = np.clip(rgb + strength*np.array([34, 6, -36]), 0, 255)
                options = [j for j in available if materials[j]["type"] == mat["type"]]
                best = min(options, key=lambda j: (np.linalg.norm(target-materials[j]["rgb"]), j))
                if best != k:
                    for p in visible:
                        if labels[p] == name and model[p] == k:
                            shifted[p] = best
            yield ("warm-" if strength == 1 else "cool-")+name, shifted


def direct(clip, run, sheet, source, report, out, goal, rounds, tone=None):
    check(1 <= rounds <= 3 and 0 < len(goal.strip()) <= 512, "invalid rounds or goal")
    out.mkdir()
    target = clip.text([goal])[0]
    with Image.open(sheet) as image:
        w, h = image.width//2, image.height//2
        views = [clip.image(image.crop((x,y,x+w,y+h))) for y in (0,h) for x in (0,w)]
    ref = unit(np.mean(views, axis=0))
    category = rank(SUBJECTS, clip.text(["voxel art of "+x for x in SUBJECTS.values()])@ref)
    materials = {m["id"]:m for m in report["materials"]}
    data = source.read_bytes()
    base = cells(source)
    kind = report["category"]
    labels = {}
    for name in report["parts"]:
        file = out/(name+".vox")
        run("part", source, file, kind, name)
        labels.update(dict.fromkeys(cells(file), name))
    check(labels.keys() == base.keys(), "part coverage")
    predictions = regions(clip, base, labels, materials, report["size"], target)
    priority = sorted(predictions, key=lambda k: -predictions[k]["goal"])
    history = []
    def score(file):
        run("render", file, "--views", "front,three-quarter,iso", "--device", "cpu",
            "--size", "224", "--output", out/(file.stem+".png"))
        images = []
        for view in ("front", "three-quarter", "iso"):
            with Image.open(out/(file.stem+"-"+view+".png")) as im:
                images.append(clip.image(im))
        emb = np.stack(images)
        return dict(goal=float(np.mean(emb[:2]@target)), reference=float(np.mean(emb[:2]@ref)),
                    holdout=float(emb[2]@target), views=(emb@target).tolist())
    initial = score(source)
    best = initial
    current = base
    selected = source
    visited = set()
    for step in range(rounds):
        ends, hidden, total = infer(current, labels)
        if step == 0:
            audit = occlusion_audit(ends, labels)
            save(out/"occlusion.json", dict(hidden=total, hypotheses=[
                [*p, hidden[p]] for p in sorted(hidden)]))
            inferred = len(hidden)
            unseen = total
        winner = None
        for tag, proposed in proposals(current, labels, ends, hidden, materials, priority):
            if tone and tag.startswith(("warm-", "cool-")) and not tag.startswith(tone+"-"):
                continue
            if proposed == current or proposed == base:
                continue
            file = out/f"r{step+1}-{tag}.vox"
            write_model(data, file, proposed)
            key = hashlib.sha256(file.read_bytes()).digest()
            if key in visited:
                file.unlink()
                continue
            visited.add(key)
            trial = dict(edit=tag, step=step+1, accepted=False, file=file.name,
                         removed=len(current)-len(proposed),
                         painted=sum(v != current[p] for p,v in proposed.items()))
            history.append(trial)
            if len(proposed) != len(current):
                info = run("analyze", file)
                if (info["components"] != 1 or info["floating"] or
                    any(a.keys() != b.keys() for a,b in zip(ends, rays(proposed))) or
                    len(proposed) < .98 * len(base)):
                    trial["reason"] = "geometry"
                    continue
            rating = score(file)
            trial["score"] = rating
            if rating["reference"] < initial["reference"]-.005:
                trial["reason"] = "reference drift"
            elif rating["goal"] <= best["goal"]+.0002:
                trial["reason"] = "insufficient gain"
            else:
                trial["reason"] = "lower ranked"
                if winner is None or rating["goal"] > winner[0]["goal"]:
                    winner = rating, file, proposed, trial
        if winner is None:
            break
        best, selected, current, trial = winner
        trial.update(accepted=True, reason="selected")
    result = dict(model="Xenova/clip-vit-base-patch32", revision=REV, runtime=ort.__version__,
                  goal=goal, tone=tone, categoryScores=category, proposals=predictions, priority=priority,
                  hidden=unseen, inferred=inferred, maskedSurface=audit, before=initial, after=best,
                  selected=selected.name, trials=history)
    save(out/"vision.json", result)
    return selected, result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--voxelier", default="voxelier")
    p.add_argument("--goal", required=True)
    p.add_argument("--tone", choices=["warm", "cool"], help="exclude opposite palette edits")
    p.add_argument("--category", choices=SUBJECTS, required=True)
    p.add_argument("--edge", type=int, default=48)
    p.add_argument("--rounds", type=int, choices=[1,2,3], default=2)
    p.add_argument("sheet", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    def run(*args):
        return json.loads(subprocess.check_output([a.voxelier,*args], timeout=180))
    clip = Clip(a.model)
    folder = a.output.resolve()
    folder.mkdir()
    source = folder/"initial.vox"
    report = run("iterate", a.sheet.resolve(), source, a.category, str(a.edge), "6")
    report["category"] = a.category
    selected, result = direct(clip, run, a.sheet, source, report, folder/"vision", a.goal, a.rounds, a.tone)
    shutil.copyfile(selected, folder/"model.vox")
    run("game", folder/"model.vox", folder/"model.glb", "0")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
