"""Render sampled Jolt poses over the original Atlas without publishing any changes."""

import argparse
import base64
from collections import defaultdict
import copy
import json
from pathlib import Path
import shutil
import tempfile

import atlas
from atlas import require
from dynamics import model, raster
from editor import Scene, View
from world_formats import vox_scene


def replay(scene, trace, cam, cli, out):
    frames = trace["frames"]
    bodies = trace["batch"]["bodies"]
    sources = {item["asset"]: model(scene, item["asset"]) for item in bodies}
    catalog = json.loads(atlas.readfile(scene.folder / "atlas.json"))
    height = catalog["size"][2]
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "Replay"
        folder.mkdir()
        for tile, record in catalog["regions"].items():
            require(
                tile == f"{record['origin'][0]//128}_{record['origin'][1]//128}",
                "invalid region id",
            )
            region = scene.folder / "regions" / tile
            require(region.resolve() == region, "invalid region")
            dest = folder / "regions" / tile
            dest.mkdir(parents=True)
            for i, page in enumerate(record["pages"]):
                path = region / f"{i}.vox"
                require(not path.is_symlink() and path.is_file(), "invalid page")
                shutil.copyfile(path, dest / path.name)
        renderer = View(Path(tmp), cli)
        try:
            for frame in frames:
                current = copy.deepcopy(catalog)
                pages = defaultdict(lambda: defaultdict(bytearray))
                palettes = defaultdict(dict)
                for item, pose in zip(bodies, frame["poses"], strict=True):
                    asset = item["asset"]
                    origin, _, recipe = raster(sources[asset], pose)
                    for i, j, k, _, _, _, color in recipe["boxes"]:
                        x, y, z = i + origin[0], j + origin[1], k + origin[2]
                        require(
                            0 <= z < height <= 256, "replay requires 8-bit page height"
                        )
                        rgb = recipe["palette"][color - 1]
                        lut = palettes[asset]
                        pages[x // 128, y // 128][asset].extend(
                            [x % 128, y % 128, z, lut.setdefault(rgb, len(lut) + 1)]
                        )
                for (x, y), group in pages.items():
                    key = f"{x}_{y}"
                    record = current["regions"].setdefault(
                        key, dict(origin=[x * 128, y * 128, 0], pages=[])
                    )
                    dest = folder / "regions" / key
                    dest.mkdir(exist_ok=True)
                    size = [128, 128, height]
                    models = {}
                    nodes = {}
                    for asset, cells in group.items():
                        # Remap to the original RGB palette for this pose.
                        palette = b"".join(
                            bytes.fromhex(rgb) + bytes([255]) for rgb in palettes[asset]
                        )
                        models[asset] = dict(
                            size=size, xyz=cells, palette=palette, materials={}
                        )
                        nodes[asset] = dict(asset=asset, turns=0, at=[0, 0, 0])
                    data = vox_scene(models, nodes, size)
                    (dest / f"{len(record['pages'])}.vox").write_bytes(data)
                    record["pages"].append(dict(sha256=atlas.sha(data)))
                (folder / "atlas.json").write_bytes(atlas.pack(current))
                request = dict(cam, atlas="Replay", tick=frame["tick"])
                if "end" in cam:
                    u = min(1, frame["tick"] / cam["end"]["tick"])
                    u = u * u * (3 - 2 * u)
                    for key in ("eye", "target"):
                        request[key] = [
                            a + (b - a) * u for a, b in zip(cam[key], cam["end"][key])
                        ]
                png, _ = renderer.render(request)
                (out / f"{frame['tick']:05d}.png").write_bytes(base64.b64decode(png))
        finally:
            renderer.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("source")
    parser.add_argument("trace", type=Path)
    parser.add_argument("camera", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--voxelier", type=Path, required=True)
    args = parser.parse_args()
    replay(
        Scene(args.root.resolve(), args.source),
        json.loads(args.trace.read_bytes()),
        json.loads(args.camera.read_bytes()),
        args.voxelier.resolve(),
        args.out,
    )
