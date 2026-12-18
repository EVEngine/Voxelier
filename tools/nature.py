"""Seeded landscape recipes. Each layer has an independent random stream."""

import biomes
import urban
from collections import Counter, defaultdict
from math import sin, sqrt
from random import Random

# Local palettes avoid remapping any hand-painted assets in the source scene.
PALETTE = "435265 65758b 91a6b5 d4e6e9 f9fcff 33594a 598354 80a856 a6bf60 e4c38d 246887 2795ac 56cbd0 d6faf6 573635 8d5439 193e40 256051 409052 85b749 e29b38 c95132 eee0b2 c24873 ffd559 91b6cd b8d4e1 e5f3f5 ffffff".split()
SPECIES = ("fir", "oak", "birch", "maple", "shrub", "flowers", "reeds", "boulder")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def integer(value, low, high):
    check(
        type(value) is int and low <= value <= high, f"expected integer {low}..{high}"
    )
    return value


def recipe(boxes):
    return dict(
        size=[max(b[i + 3] for b in boxes) + 1 for i in range(3)],
        boxes=boxes,
        palette=PALETTE,
    )


def blob(boxes, x, y, z, a, b, c, color):
    for k in range(-c, c + 1):
        for j in range(-b, b + 1):
            s = 1 - (j / b) ** 2 - (k / c) ** 2
            if s >= 0:
                i = int(a * sqrt(s))
                boxes.append([x - i, y + j, z + k, x + i, y + j, z + k, color])


def cloud(seed, scale):
    rng = Random(seed)
    boxes = []
    center = rng.randint(1, 3)
    for i in range(5):
        r = scale * (rng.randint(3, 4) if i == center else rng.randint(1, 3))
        x = (4 + 4 * i) * scale
        y = 5 * scale + rng.randint(-2 * scale, 2 * scale)
        blob(boxes, x, y, r, r + scale, 3 * scale, r, 27)
        blob(boxes, x, y, r + scale, r, 3 * scale, r, 28)
        blob(boxes, x, y, r + 2 * scale, r, 2 * scale, r, 29)
    boxes.append([3 * scale, 3 * scale, 0, 21 * scale, 7 * scale, scale, 26])
    return dict(recipe(boxes), cloud=dict(seed=seed, scale=scale))


def is_cloud(spec):
    if "cloud" not in spec:
        return False
    tag = spec["cloud"]
    expected = cloud(integer(tag["seed"], 0, 2**32 - 1), integer(tag["scale"], 1, 4))
    check(
        all(spec.get(k) == expected[k] for k in ("size", "boxes", "palette")),
        "invalid cloud geometry",
    )
    return True


def flora(kind, variant):
    if kind in biomes.NEW:
        return biomes.resource(kind, variant, blob, recipe)
    r = variant + 3
    x = r + 1
    boxes = []

    def box(*values):
        boxes.append(list(values))

    if kind == "fir":
        box(x, x, 0, x, x, 4 * r, 15)
        for j in range(3):
            for k in range(2 * r):
                w = max(0, r - j - k // 2)
                z = r + j * r + k
                box(x - w, x - w // 2, z, x + w, x + w // 2, z, 17 + j)
                box(x - w // 2, x - w, z, x + w // 2, x + w, z, 17 + j)
    elif kind in ("oak", "maple", "birch"):
        trunk = 23 if kind == "birch" else 16
        box(x, x, 0, x, x, 3 * r, trunk)
        if kind == "birch":
            for k in range(2, 2 * r, 3):
                box(x, x, k, x, x, k, 15)
        low, high = {"oak": (18, 19), "maple": (22, 21), "birch": (19, 20)}[kind]
        blob(boxes, x, x, 2 * r + 1, r + 1, r, r, low)
        blob(boxes, x - 1, x, 3 * r, r, r, r + (r if kind == "birch" else 0), high)
    elif kind == "boulder":
        blob(boxes, x, x, r - 1, r, r - 1, r - 1, 2)
        blob(boxes, x - 1, x, r, r - 1, r - 2, r - 1, 3)
    elif kind == "shrub":
        blob(boxes, x, x, 2, r, r - 1, 2, 19)
        blob(boxes, x, x, 3, r - 1, r - 2, 2, 20)
    else:
        for i, j in [(0, 1), (1, 0), (1, 2), (2, 1)]:
            height = 1 + (i + variant) % 3
            box(i, j, 0, i, j, height, 7 if kind == "reeds" else 19)
            box(i, j, height, i, j, height, 10 if kind == "reeds" else 23 + variant)
    return recipe(boxes)


def generate(doc, req, ident, existing=None):
    if "urban" in req:
        return urban.build(doc, req, ident, recipe, integer)
    name = ident(req.get("key", "wild"))
    seed = integer(req.get("seed", 0), 0, 2**32 - 1)
    x0, y0, w, d = req["area"]
    check(
        all(type(i) is int for i in (x0, y0, w, d))
        and min(x0, y0) >= 0
        and 16 <= w <= 768
        and 16 <= d <= 768
        and w * d <= 262144,
        "invalid nature area",
    )
    assets = dict(doc.get("assets", {}))
    nodes = dict(doc.get("nodes", {}))
    result = dict(
        doc, assets=assets, nodes=nodes, size=doc.get("size", [x0 + w, y0 + d, 256])
    )
    sx, sy, sz = result["size"]
    if req.get("expand") is True:
        sx, sy = max(sx, x0 + w), max(sy, y0 + d)
        result["size"] = [sx, sy, sz]
    check(x0 + w <= sx and y0 + d <= sy, "nature area outside world")
    included = set(req) - {"key", "area", "seed", "expand"}
    check(
        included and included <= {"mountains", "river", "plants", "clouds", "biomes"},
        "select mountains, river, plants or clouds",
    )
    fields = {
        "biomes": {
            "base",
            "zones",
            "moisture",
            "temperature",
            "beachDepth",
            "density",
            "species",
            "lakes",
            "caves",
            "evolution",
        },
        "mountains": {"peaks", "height", "snow"},
        "river": {"mouth", "drop", "radius"},
        "plants": {"count", "species", "ground"},
        "clouds": {"count", "scale", "altitude"},
    }
    for layer in included:
        check(
            isinstance(req[layer], dict) and req[layer].keys() <= fields[layer],
            "invalid " + layer + " options",
        )
    created = set()
    counts = Counter()

    aliases = {}

    def place(key, spec, x, y, z, kind):
        label = ident(name + "_" + key)
        if "evolution" in req.get("biomes", {}) and key not in aliases:
            aliases[key] = next((k for k, old in assets.items() if old == spec), label)
        label = aliases.get(key, label)
        if label not in created and not (key in aliases and assets.get(label) == spec):
            check(label not in assets, "asset already exists " + label)
            assets[label] = spec
            created.add(label)
        node = ident(name + "_item" + str(sum(counts.values())))
        check(node not in nodes, "instance already exists " + node)
        nodes[node] = dict(asset=label, at=[x0 + x, y0 + y, z])
        counts[kind] += 1
        if kind == "water":
            summary["river"].setdefault("instances", []).append(node)

        return node

    biome_top = 0
    step = 4
    nx, ny = w // step, d // step
    heights = {}
    height = snow = 0
    wet = {}
    stream = []
    summary = dict(seed=seed, area=req["area"], counts=counts)
    if "mountains" in req or "river" in req or "biomes" in req:
        check(w % step == d % step == 0, "terrain dimensions must be multiples of four")
        m = req.get("mountains", {})
        height = integer(m.get("height", 100 if "mountains" in req else 0), 0, 220)
        snow = integer(m.get("snow", int(height * 0.74)), 0, 255)
        rng = Random(seed)
        peaks = []
        if height:
            number = integer(m.get("peaks", max(2, w // 64)), 1, 24)
            for i in range(number):
                peaks.append(
                    (
                        (i + rng.uniform(0.2, 0.8)) * nx / number,
                        ny * rng.uniform(0.45, 0.85),
                        rng.uniform(0.68, 1),
                        rng.uniform(0.65, 1.1),
                    )
                )
        # Layered value noise perturbs each ridge while preserving a coastal falloff.
        noise = {}

        def sample(x, y, period):
            a, b = x // period, y // period
            u, v = x / period - a, y / period - b
            value = 0
            for i in (0, 1):
                for j in (0, 1):
                    key = (period, a + i, b + j)
                    if key not in noise:
                        noise[key] = rng.uniform(-1, 1)
                    value += noise[key] * (u if i else 1 - u) * (v if j else 1 - v)
            return value

        if "river" in req:
            river = req["river"]
            radius = integer(river.get("radius", 1), 1, min(6, (nx - 2) // 2))
            center = integer(river.get("mouth", nx // 2), radius, nx - radius - 1)
            drop = integer(river.get("drop", min(24, ny)), 0, 128)
            bend = Random(seed + 2027).uniform(0, 6)
            last = center
            for j in range(ny):
                ideal = (
                    center
                    + nx * 0.08 * (sin(j * 0.16 + bend) - sin(bend))
                    + nx * 0.05 * sin(j * 0.31)
                )
                x = max(
                    radius,
                    min(nx - radius - 1, last + max(-1, min(1, round(ideal) - last))),
                )
                level = int(drop * (j / (ny - 1)) ** 1.6)
                stream.append([x, j, level])
                for i in range(x - radius, x + radius + 1):
                    wet[i, j] = level
                last = x
            summary["river"] = {
                "path": [
                    [x0 + i * 4 + 2, y0 + j * 4 + 2, z] for i, j, z in reversed(stream)
                ],
                "width": 4 * (2 * radius + 1),
            }
        for j in range(ny):
            for i in range(nx):
                rough = (
                    0.095 * sample(i, j, 6)
                    + 0.044 * sample(i, j, 3)
                    + 0.013 * sample(i, j, 1)
                )
                ridge = max(
                    (
                        strength
                        * max(
                            0,
                            1
                            - sqrt(((i - a) * ratio) ** 2 + (j - b) ** 2) / (ny * 0.56),
                        )
                        for a, b, strength, ratio in peaks
                    ),
                    default=0,
                )
                coast = min(1, (j + 1) / max(1, ny * 0.32))
                z = round(3 + height * coast * max(0, 0.04 + ridge + rough))
                if stream:
                    x, _, level = stream[j]
                    distance = abs(x - i) - radius
                    if distance <= 0:
                        z = level
                    else:
                        z = max(level + 1, min(z, level + distance * distance + 1))
                heights[i, j] = min(z, 250)
        if "biomes" in req:
            check(not existing, "use ground scattering separately")
            biome_top = biomes.generate(
                req, heights, wet, summary, place, recipe, flora, integer
            )
        else:
            summary["peak"] = max(heights.values())
            check(summary["peak"] < sz, "terrain exceeds world height")
            # Surface tiles use closed vertical skirts to avoid filling invisible mountain interiors.
            tiles = defaultdict(list)
            for (i, j), z in heights.items():
                liquid = (i, j) in wet
                x, y = i * 4 % 128, j * 4 % 128
                boxes = tiles[i // 32, j // 32, liquid]
                if liquid:
                    boxes.append([x, y, 0, x + 3, y + 3, z, 11])
                    c = 12 if (i * 31 + j * 17) % 7 else 13
                    boxes.append([x, y, z, x + 3, y + 3, z, c])
                    if j and stream[j - 1][2] < z and (i * 3 + j) % 5 < 2:
                        boxes.append([x, y, z, x + 3, y, z, 14])
                    continue
                neighbors = [
                    heights.get((i + u, j + v), -1)
                    for u, v in ((1, 0), (-1, 0), (0, 1), (0, -1))
                ]
                slope = max(abs(z - v) for v in neighbors)
                if height and z >= snow:
                    c = 4 if slope > 8 else 5
                elif slope > 6 or height and z > height * 0.55:
                    c = 1 + ((i // 3 + j // 4) % 3)
                elif stream and abs(i - stream[j][0]) <= radius + 1:
                    c = 10
                else:
                    c = 7 + int(sample(i, j, 5) > 0.12)
                if not boxes and z:
                    boxes.append([x, y, 0, x, y, z - 1, 1])
                boxes.append([x, y, z, x + 3, y + 3, z, c])
                for v, (a, b, A, B) in zip(
                    neighbors, [(3, 0, 3, 3), (0, 0, 0, 3), (0, 3, 3, 3), (0, 0, 3, 0)]
                ):
                    if v < z:
                        boxes.append(
                            [
                                x + a,
                                y + b,
                                max(0, v),
                                x + A,
                                y + B,
                                z - 1,
                                c if z - v <= 3 or c in (4, 5) else 2,
                            ]
                        )
            for (i, j, liquid), boxes in tiles.items():
                k = "water" if liquid else "land"
                place(f"{k}_{i}_{j}", recipe(boxes), 128 * i, 128 * j, 0, k)

    blocked = set()
    if existing:
        check(included == {"plants"}, "ground scatter requires a plants-only request")
        placed, models, columns = existing
        allowed = req["plants"]["ground"]
        check(
            isinstance(allowed, list) and allowed and set(allowed) <= assets.keys(),
            "unknown ground assets",
        )
        surface = {}
        allowed = set(allowed)
        cache = {}
        total = 0
        for node in placed.values():
            if "asset" not in node:
                continue
            key = node["asset"]
            total += len(models[key]["xyz"]) // 4
            check(total <= 32000000, "scene exceeds voxel budget")
            a, b, c = node["at"]
            if is_cloud(assets[key]):
                continue
            for (u, v), bits in columns(models, cache, key, node["turns"]).items():
                x, y = a + u - x0, b + v - y0
                if not (0 <= x < w and 0 <= y < d):
                    continue
                pos = x // 4, y // 4
                if key not in allowed:
                    blocked.add(pos)
                else:
                    surface[x, y] = max(
                        surface.get((x, y), -1), c + bits.bit_length() - 1
                    )
                    if x % 4 == 2 and y % 4 == 2:
                        heights[pos] = surface[x, y]
        summary["ground"] = sorted(allowed)
    top = max(biome_top, max(heights.values(), default=-1))
    if "plants" in req and "biomes" not in req:
        conf = req["plants"]
        rng = Random(seed + 1001)
        count = integer(conf.get("count", max(1, w * d // 200)), 1, 3000)
        kinds = conf.get("species", list(SPECIES))
        check(
            isinstance(kinds, list)
            and kinds
            and set(kinds) <= set(SPECIES + biomes.NEW),
            "unknown species",
        )
        variants = {(k, v): flora(k, v) for k in kinds for v in range(3)}
        # Only test ground under the actual shape. Crowns can extend above shorter neighbors.
        footprints = {}
        for key, spec in variants.items():
            a, b, _ = spec["size"]
            low = {}
            for x, y, z, X, Y, Z, color in spec["boxes"]:
                for u in range((2 - a // 2 + x) // 4, (2 - a // 2 + X) // 4 + 1):
                    for t in range((2 - b // 2 + y) // 4, (2 - b // 2 + Y) // 4 + 1):
                        low[u, t] = min(low.get((u, t), z), z)
            footprints[key] = low
        taken = set()
        placed = 0
        for _ in range(count * 60):
            if placed >= count:
                break
            i, j = rng.randrange(nx), rng.randrange(ny)
            if (i, j) in wet or (existing and (i, j) not in heights):
                continue
            z = heights.get((i, j), -1) + 1
            bank = stream and abs(i - stream[j][0]) == radius + 1
            if len(kinds) == 1:
                k = kinds[0]
            else:
                choices = [k for k in kinds if (k != "reeds" or bank)]
                if not choices:
                    continue
                if bank and "reeds" in kinds and rng.random() < 0.45:
                    k = "reeds"
                elif height and z > snow:
                    continue
                elif height and z > height * 0.26 and "fir" in choices:
                    k = "fir"
                else:
                    trees = [
                        k for k in choices if k in ("fir", "oak", "birch", "maple")
                    ]
                    k = rng.choice(trees if trees and rng.random() < 0.78 else choices)
            v = rng.randrange(3)
            spec = variants[k, v]
            a, b, c = spec["size"]
            x, y = 4 * i + 2 - a // 2, 4 * j + 2 - b // 2
            if x < 0 or y < 0 or x + a > w or y + b > d or z + c > sz:
                continue
            cells = {
                (u, t)
                for u in range(x // 4, (x + a - 1) // 4 + 1)
                for t in range(y // 4, (y + b - 1) // 4 + 1)
            }
            if (
                taken & cells
                or blocked & cells
                or any(
                    heights.get((i + u, j + t), -1) >= z + offset
                    or (i + u, j + t) in wet
                    for (u, t), offset in footprints[k, v].items()
                )
            ):
                continue
            if existing:
                # Check the exact occupied footprint, including low branches on sloped ground.
                support = False
                collision = False
                for u, t, lo, U, T, hi, _ in spec["boxes"]:
                    for xx in range(x + u, x + U + 1):
                        for yy in range(y + t, y + T + 1):
                            ground = surface.get((xx, yy), -1)
                            if ground >= z + lo:
                                collision = True
                                break
                            if lo == 0 and ground == z - 1:
                                support = True
                        if collision:
                            break
                    if collision:
                        break
                if collision or not support:
                    continue
            taken.update(cells)
            place(k + str(v), spec, x, y, z, k)
            placed += 1
            top = max(top, z + c - 1)
        check(placed, "no suitable planting sites")
        summary["plants"] = dict(requested=count, placed=placed)
    if "clouds" in req:
        conf = req["clouds"]
        rng = Random(seed + 5003)
        count = integer(conf.get("count", 3), 1, 100)
        scale = integer(conf.get("scale", 1), 1, 4)
        low = integer(conf.get("altitude", max(top + 4, sz * 2 // 3)), 0, sz - 1)
        check(low > top, "clouds would intersect landscape")
        used = set()
        for i in range(count):
            spec = cloud(rng.randrange(2**32), max(1, scale - (i % 2)))
            a, b, c = spec["size"]
            check(
                w >= a and d >= b and low + c <= sz,
                "cloud does not fit area or altitude",
            )
            for _ in range(100):
                x, y = rng.randrange(w - a + 1), rng.randrange(d - b + 1)
                cells = {
                    (u, t)
                    for u in range(x // 4, (x + a - 1) // 4 + 1)
                    for t in range(y // 4, (y + b - 1) // 4 + 1)
                }
                if not cells & used:
                    used.update(cells)
                    place(
                        "cloud" + str(i),
                        spec,
                        x,
                        y,
                        rng.randint(low, min(low + 10, sz - c)),
                        "cloud",
                    )
                    break
            else:
                raise ValueError("not enough room for clouds")
    check(created, "empty nature request")
    summary.update(assets=len(created), instances=sum(counts.values()))
    return result, summary


def verify(summary, placed, models, columns):
    if "urban" in summary:
        urban.verify(summary["urban"], placed, models, columns)
        return
    if "biomes" in summary:
        biomes.verify(
            summary["biomes"], placed, models, columns, summary.get("evolution")
        )
    if "river" not in summary:
        return
    river = summary["river"]
    cells = {}
    cache = {}
    for name in river["instances"]:
        node = placed[name]
        x, y, z = node["at"]
        for (i, j), bits in columns(
            models, cache, node["asset"], node["turns"]
        ).items():
            cells[x + i, y + j] = bits << z
    # Flood only across faces with a shared water voxel, never across diagonal corners.
    path = river["path"]
    stack = [tuple(path[0][:2])]
    seen = set()
    while stack:
        p = stack.pop()
        if p in seen:
            continue
        seen.add(p)
        x, y = p
        for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if cells[p] & cells.get(q, 0) and q not in seen:
                stack.append(q)
    check(len(seen) == len(cells), "disconnected river")
    previous = 256
    for x, y, z in path:
        check(
            cells.get((x, y), 0).bit_length() == z + 1 and z <= previous,
            "invalid downstream elevation",
        )
        previous = z
    river["connectedColumns"] = len(seen)
