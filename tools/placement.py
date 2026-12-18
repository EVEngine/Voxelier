"""Grid-constrained gravity and static equilibrium for immutable Atlas instances."""

import json
import math

import atlas
from atlas import require
import world
from world_formats import parse_vox


def cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def stability(contacts, center):
    """Signed distance from the projected mass center to the support polygon."""
    points = sorted(
        {(x + i, y + j) for x, y in contacts for i in (0, 1) for j in (0, 1)}
    )

    def chain(items):
        out = []
        for p in items:
            while len(out) >= 2 and cross(out[-2], out[-1], p) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]

    hull = chain(points) + chain(reversed(points))
    return min(
        cross(a, b, center) / math.dist(a, b) for a, b in zip(hull, hull[1:] + hull[:1])
    )


def settle(body, obstacles, release):
    # Columns contain local Z bitsets. Only the bottom voxel of each contiguous
    # run can strike a surface first, including under overhangs and in cavities.
    contacts = set()
    distance = release + 256
    sx = sy = mass = 0
    for xy, bits in body.items():
        solid = obstacles.get(xy, 0)
        require(not (solid & (bits << release)), f"release intersects geometry at {xy}")
        n = bits.bit_count()
        mass += n
        sx += (2 * xy[0] + 1) * n
        sy += (2 * xy[1] + 1) * n
        bottoms = bits & ~(bits << 1)
        while bottoms:
            bit = bottoms & -bottoms
            z = release + bit.bit_length() - 1
            gap = z - (solid & ((1 << z) - 1)).bit_length()
            if gap < distance:
                distance = gap
                contacts.clear()
            if gap == distance:
                contacts.add(xy)
            bottoms -= bit
    require(mass and distance <= release, "prefab pivot would fall below the world")
    center = [sx / (2 * mass), sy / (2 * mass)]
    margin = stability(contacts, center)
    require(margin > 1e-7, f"unstable landing: support margin {margin:.3f} voxels")
    return dict(
        fall=distance,
        center=center,
        margin=margin,
        contacts=len(contacts),
        footprint=len(body),
    )


def plan(scene, source, at, copy=None):
    require(
        isinstance(at, list) and len(at) == 3 and all(type(x) == int for x in at),
        "expected integer release XYZ",
    )
    old = scene.nodes[source]
    name = source if copy is None else world.ident(copy)
    require(copy is None or name not in scene.nodes, "copy needs a new instance name")
    require(
        copy is not None or not ("parent" in old or "snap" in old),
        "copy anchored objects instead",
    )
    node = dict(asset=old["asset"], turns=old["turns"], at=at)
    box = atlas.bounds(scene.models[node["asset"]], node)
    require(
        all(0 <= a < b <= c for a, b, c in zip(box, box[3:], scene.size)),
        "release outside world",
    )
    cache = {}

    def columns(obj):
        asset = world.ident(obj["asset"])
        key = asset, obj["turns"]
        if key not in cache:
            folder = scene.folder / "assets"
            require(folder.resolve() == folder, "invalid asset folder")
            data = atlas.readfile(folder / (asset + ".vox"))
            require(atlas.sha(data) == scene.models[asset][".vox"], "modified prefab")
            world.columns({asset: parse_vox(data)}, cache, *key)
        return cache[key]

    x, y, z = at
    body = {(x + i, y + j): bits for (i, j), bits in columns(node).items()}
    solid = {}
    candidates = {}
    regions = json.loads(atlas.readfile(scene.folder / "atlas.json"))["regions"]
    l, b, _, r, t, h = box
    for i in range(l // 128, (r - 1) // 128 + 1):
        for j in range(b // 128, (t - 1) // 128 + 1):
            folder = scene.folder / "regions" / f"{i}_{j}"
            require(folder.resolve() == folder, "invalid region")
            if folder.name in regions:
                data = atlas.readfile(folder / "spatial.json")
                require(
                    atlas.sha(data) == regions[folder.name]["indexHash"],
                    "modified region index",
                )
                candidates.update(json.loads(data))
    supports = {}
    for other, entry in candidates.items():
        if other == name:
            continue
        a, c, d, e, f, _ = entry["bounds"]
        if a >= r or c >= t or d >= h or e <= l or f <= b:
            continue
        obj = scene.nodes[other]
        ox, oy, oz = obj["at"]
        cols = columns(obj)
        hits = {}
        for u in range(max(a, l), min(e, r)):
            for v in range(max(c, b), min(f, t)):
                xy = (u, v)
                if xy not in body:
                    continue
                bits = cols.get((u - ox, v - oy), 0) << oz
                if bits:
                    solid[xy] = solid.get(xy, 0) | bits
                    hits[xy] = bits
        if hits:
            supports[other] = hits
    report = settle(body, solid, z)
    end = z - report["fall"]
    owners = []
    for other, hits in supports.items():
        if any(bits & ((body[xy] << end) >> 1) for xy, bits in hits.items()):
            require(
                candidates[other]["kind"] not in ("water", "cloud"),
                "water and clouds cannot support rigid placement",
            )
            owners.append(other)
    node["at"] = [x, y, end]
    if copy is None:
        orig = scene.boxes[source]
        l, b, r, t = min(l, orig[0]), min(b, orig[1]), max(r, orig[3]), max(t, orig[4])
    report.update(
        id=name, release=at, at=node["at"], supports=sorted(owners) or ["world floor"]
    )
    return report, dict(put={name: node}, area=[l, b, r - l, t - b])


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    from editor import Scene

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("source")
    parser.add_argument("id")
    parser.add_argument("at", nargs=3, type=int, metavar="XYZ")
    parser.add_argument("--copy")
    args = parser.parse_args()
    try:
        report, patch = plan(
            Scene(args.root.resolve(), args.source), args.id, args.at, args.copy
        )
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, json.dumps(dict(error=str(exc))) + "\n")
    print(json.dumps(dict(placement=report, patch=patch)))
