"""Four-cell biome raster, shared rock strata and feature-specific material checks."""

import evolution
import settlement
from collections import Counter, defaultdict
from math import sin, cos
from random import Random

EXTRA = "efc684 d79050 b35c38 fbe1a7 457569 619b84 2d5660 c8db72 d06446 eca856 d7bf9b 796056 83d7ce 6f5095 a99077 41624d".split()
HABITATS = {
    "forest": (
        "oak",
        "fir",
        "maple",
        "birch",
        "deadwood",
        "mushroom",
        "shrub",
        "megalith",
    ),
    "meadow": ("flowers", "shrub", "birch", "oak", "mushroom", "deadwood", "megalith"),
    "beach": ("palm", "deadwood", "boulder", "reeds"),
    "desert": ("cactus", "megalith", "deadwood", "boulder"),
    "swamp": ("reeds", "deadwood", "mushroom", "willow", "shrub"),
    "alpine": ("fir", "megalith", "boulder"),
}
NEW = ("megalith", "deadwood", "mushroom", "palm", "cactus", "willow")
DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pair(p):
    require(
        isinstance(p, list) and len(p) == 2 and all(type(v) is int for v in p),
        "expected two integer cell coordinates",
    )
    return p


def resource(kind, v, blob, recipe):
    boxes = []

    def b(*args):
        boxes.append(list(args))

    if kind == "megalith":
        r = 5 + v
        for j in range(2 * r + 2):
            a = max(1, min(1 + 2 * j, r - abs(j - r) // 3 - j // 5))
            b(r - a, r - a + 1, j, r + a, r + a - 1, j, 1 if j < r // 2 else 2)
            b(r - a + 1, r - a, j, r + a - 1, r + a, j, 3 if j >= 2 * r else 2)
        b(r - 1, r - 2, 2 * r + 2, r + 1, r + 1, 2 * r + 2, 3)
    elif kind == "deadwood":
        b(0, 2, 0, 9 + 2 * v, 4, 2, 15)
        b(0, 3, 1, 0, 3, 1, 23)
        b(9 + 2 * v, 3, 1, 9 + 2 * v, 3, 1, 23)
        b(3, 3, 3, 4, 3, 5 + v, 16)
        b(4, 3, 5 + v, 6, 3, 5 + v, 15)
        b(7, 0, 1, 8, 2, 2, 16)
        b(1, 2, 3, 2, 3, 3, 7)
    elif kind == "mushroom":
        for x, y, h in ((2, 2, 4 + v), (5, 5, 2), (1, 6, 1)):
            b(x, y, 0, x, y, h, 23)
            r = 2 if x == 2 else 1
            b(x - r, y - r + 1, h, x + r, y + r - 1, h, 22)
            b(x - r + 1, y - r, h, x + r - 1, y + r, h, 22)
            b(
                x - r + 1,
                y - r + 1,
                h + 1,
                x + r - 1,
                y + r - 1,
                h + 1,
                22 if v != 1 else 21,
            )
            b(x, y, h + 1, x, y, h + 1, 5)
    elif kind == "palm":
        h = 12 + v * 3
        for j in range(h):
            i = 5 + min(2, j // 5)
            b(i, 7, j, i + 1, 8, j, 16 if j % 3 else 10)
        for j in range(1, 8):
            z = h + 2 - j * j // 10
            for x, y in ((7 + j, 7), (7 - j, 7), (7, 7 + j), (7, 7 - j)):
                b(x, y, z, x + 1, y + 1, z + 1, 19 if j < 5 else 20)
        b(7, 7, h - 1, 8, 8, h + 3, 18)
    elif kind == "willow":
        b(6, 6, 0, 7, 7, 13, 15)
        blob(boxes, 7, 7, 13, 7, 7, 4, 18)
        for i in range(2, 13, 2):
            for x, y in ((i, 2), (i, 12), (2, i), (12, i)):
                b(x, y, 4 + (i + v) % 5, x, y, 13, 19)
    elif kind == "cactus":
        b(3, 1, 0, 5, 3, 10 + v, 18)
        for x, z in ((0, 4), (7, 6)):
            b(min(x, 4), 1, z, max(x, 4), 2, z + 1, 19)
            b(x, 1, z, x + 1, 2, z + 4, 19)
        b(4, 2, 11 + v, 5, 2, 11 + v, 24)
    spec = recipe(boxes)
    return dict(spec, palette=spec["palette"] + EXTRA)


def generate(req, heights, wet, summary, place, make, flora, integer):
    recipe = make

    def make(boxes):
        spec = recipe(boxes)
        return dict(spec, palette=spec["palette"] + EXTRA)

    x0, y0, w, d = req["area"]
    nx, ny = w // 4, d // 4
    cfg = req["biomes"]
    seed = req.get("seed", 0)
    rng = Random(seed + 661)
    base = cfg.get("base", "auto")
    require(base == "auto" or base in HABITATS, "invalid base biome")
    zones = cfg.get("zones", [])
    require(isinstance(zones, list) and len(zones) <= 32, "invalid zones")
    for zone in zones:
        require(
            zone.keys() <= {"kind", "center", "radius"} and zone["kind"] in HABITATS,
            "invalid biome zone",
        )
        pair(zone["center"])
        require(min(pair(zone["radius"])) > 0, "invalid zone radius")
    choices = {**HABITATS, **cfg.get("species", {})}
    for k, v in choices.items():
        require(
            k in HABITATS
            and isinstance(v, (tuple, list))
            and set(v) <= set(HABITATS[k]),
            "invalid resources for " + k,
        )
    density = {**dict.fromkeys(HABITATS, 100), **cfg.get("density", {})}
    for k, v in density.items():
        require(k in HABITATS, "invalid density biome")
        integer(v, 0, 100)
    edge = integer(cfg.get("beachDepth", 0), 0, ny)
    temp = integer(cfg.get("temperature", 50), 0, 100)
    moisture = integer(cfg.get("moisture", 50), 0, 100)
    types = {}
    water = {}
    reserve = set()
    for (i, j), z in heights.items():
        if (i, j) in wet:
            types[i, j] = "river"
            water[i, j] = "water"
            continue
        heat = temp + 22 * sin(i * 0.14 + seed) + 8 * cos(j * 0.41) - z * 0.45
        rain = moisture + 26 * cos(j * 0.21 + seed) + 15 * sin(i * 0.3)
        k = base
        if k == "auto":
            k = (
                "alpine"
                if heat < 14
                else (
                    "desert"
                    if heat > 55 and rain < 44
                    else (
                        "swamp"
                        if rain > 73 and z < 12
                        else "forest" if rain > 48 else "meadow"
                    )
                )
            )
        for zone in zones:
            cx, cy = zone["center"]
            rx, ry = zone["radius"]
            if ((i - cx) / rx) ** 2 + ((j - cy) / ry) ** 2 <= 1 + 0.09 * sin(
                i + j * 0.63
            ):
                k = zone["kind"]
        if j < edge:
            k = "beach"
        types[i, j] = k
        if k == "beach":
            z = min(z, 1 + j // 2)
        if k == "desert":
            z += round(4 + 3 * sin(i * 0.42 + j * 0.23) + 1.5 * cos(j * 0.71))
        if k == "swamp":
            z = 2
            if sin(i * 0.72) + cos(j * 0.8) + rng.uniform(-0.5, 0.5) > 0.18:
                z = 1
                water[i, j] = "marsh"
        if wet:
            z = max(
                [z]
                + [
                    wet[i + a, j + b] + 1
                    for a, b in DIRECTIONS
                    if (i + a, j + b) in wet
                ]
            )
        heights[i, j] = min(250, z)

    lakes = []
    caves = []
    spill = {}
    banks_foam = set()

    def protect(region):
        require(
            region <= types.keys()
            and not region.intersection(reserve)
            and not region.intersection(wet),
            "feature outside area or overlapping another feature",
        )
        reserve.update(region)
        for p in region:
            water.pop(p, None)

    for lake in cfg.get("lakes", []):
        require(
            lake.keys() <= {"center", "radius", "level", "fall"}, "invalid lake options"
        )
        cx, cy = pair(lake["center"])
        rx, ry = pair(lake["radius"])
        require(2 <= min(rx, ry) and max(rx, ry) <= 80, "invalid lake radius")
        level = integer(lake.get("level", 3), 1, 120)
        drop = integer(lake.get("fall", 0), 0, 90)
        basin = {
            (cx + i, cy + j)
            for i in range(-rx, rx + 1)
            for j in range(-ry, ry + 1)
            if (i / rx) ** 2 + (j / ry) ** 2 <= 1
        }
        if drop:
            basin.update((cx + u, cy + ry) for u in (-1, 1))
        banks = {(x + a, y + b) for x, y in basin for a, b in DIRECTIONS} - basin
        lip = cy + ry + 1
        ridge = (
            {(i, j) for i in range(cx - 5, cx + 6) for j in range(lip, lip + 6)}
            if drop
            else set()
        )
        protect(basin | banks | ridge)
        for p in banks:
            heights[p] = level + 1
            types[p] = "beach"
        for p in basin:
            water[p] = "lake"
            heights[p] = level
        feature = dict(
            center=[x0 + cx * 4 + 2, y0 + cy * 4 + 2, level], columns=16 * len(basin)
        )
        if drop:
            for i, j in ridge:
                heights[i, j] = level + max(
                    1,
                    drop
                    + 1
                    - max(0, abs(i - cx) - 2) * drop // 4
                    - max(0, j - lip - 3) * 2,
                )
                types[i, j] = "alpine"
            for j in range(lip, lip + 5):
                for i in range(cx - 1, cx + 2):
                    heights[i, j] = level + drop
                    water[i, j] = "cascade"
                    if j == lip:
                        spill[i, j] = level
            banks_foam.update((cx + u, lip - 1) for u in range(-1, 2))
            feature["waterfall"] = dict(
                lip=[x0 + cx * 4 + 2, y0 + lip * 4, level + drop], drop=drop
            )
        lakes.append(feature)

    voids = {}
    crystals = set()
    path = set()
    for cave in cfg.get("caves", []):
        require(
            cave.keys() <= {"entrance", "length", "clearance"}, "invalid cave options"
        )
        cx, cy = pair(cave["entrance"])
        length = integer(cave.get("length", 6), 4, 24)
        clearance = integer(cave.get("clearance", 9), 4, 20)
        region = {
            (i, j)
            for i in range(cx - 5, cx + 6)
            for j in range(cy - 2, cy + length + 3)
        }
        apron = {
            (i, j) for i in range(cx - 2, cx + 3) for j in range(max(0, cy - 6), cy - 2)
        }
        protect(region | apron)
        floor = min(heights[cx, cy], 8)
        for i, j in apron:
            heights[i, j] = max(2, floor - max(0, cy - j - 2))
            path.add((i, j))
        for i, j in region:
            a, b = abs(i - cx), j - cy
            types[i, j] = "alpine"
            heights[i, j] = (
                floor
                if b < 0
                else floor
                + max(
                    2,
                    clearance
                    + 14
                    - 2 * a
                    - abs(b - length // 2)
                    + int(3 * sin(i * 2.4 + j)),
                )
            )
            if 0 <= b < length and a <= (2 if b >= length // 2 else 1):
                top = floor + clearance - a
                voids[i, j] = (floor, top)
                if a and (i + j) % 3 == 0:
                    crystals.add((i, j))
                heights[i, j] = max(heights[i, j], top + 3)
        for j in range(cy - 2, cy):
            for i in range(cx - 1, cx + 2):
                path.add((i, j))
        caves.append(
            dict(
                entrance=[x0 + cx * 4 + 2, y0 + cy * 4, floor + 1],
                length=length * 4,
                clearance=clearance,
            )
        )
    # Terraces blend exposed banks into adjacent hills without moving the waterline.
    for _ in range(4):
        original = heights.copy()
        for p, z in original.items():
            if p in reserve or p in water or p in wet:
                continue
            i, j = p
            low = min(original.get((i + a, j + b), z) for a, b in DIRECTIONS)
            lower = max(
                [0]
                + [
                    wet[i + a, j + b] + 1
                    for a, b in DIRECTIONS
                    if (i + a, j + b) in wet
                ]
            )
            heights[p] = max(lower, min(z, low + (3 if types[p] == "desert" else 4)))
    eco = None
    if "evolution" in cfg:
        require(
            not (wet or lakes or caves),
            "automatic drainage requires unmodified terrain",
        )
        opts = cfg["evolution"]
        eco = summary["evolution"] = evolution.evolve(
            heights, types, water, reserve, opts, seed, integer
        )
        if "population" in opts:
            require(not opts.get("sites"), "population replaces individual sites")
            eco["settlement"] = settlement.plan(
                heights,
                types,
                water,
                reserve,
                integer(opts["population"], 1, 500),
                place,
                make,
                x0,
                y0,
            )
        else:
            eco["sites"] = evolution.settle(
                heights,
                types,
                water,
                reserve,
                opts.get("sites", []),
                place,
                make,
                x0,
                y0,
            )
        eco["edges"] = []
        for (i, j), (u, v) in eco.pop("channels"):
            z = heights[u, v]
            spill[i, j] = z
            eco["edges"].append(
                [
                    [x0 + i * 4 + 2, y0 + j * 4 + 2, heights[i, j]],
                    [x0 + u * 4 + 2, y0 + v * 4 + 2, z],
                ]
            )
    summary["peak"] = max(heights.values())
    report = summary["biomes"] = dict(
        coverage=Counter(types.values()),
        lakes=lakes,
        caves=caves,
        marshColumns=16 * sum(k == "marsh" for k in water.values()),
        resources={},
        map=[
            "".join(
                (
                    dict(
                        forest="F",
                        meadow="M",
                        desert="D",
                        alpine="A",
                        beach="B",
                        swamp="S",
                        river="R",
                    )[types[i, j]]
                    if (i, j) not in water
                    else "~"
                )
                for i in range(nx)
            )
            for j in range(ny)
        ],
    )
    # Reuse strata across columns. Only the surface skin and cave roofs are unique.
    chunks = defaultdict(list)
    for (i, j), z in heights.items():
        p = i, j
        k = types[p]
        layer = water.get(p, "terrain")
        spans = chunks[i // 32, j // 32, layer]
        x, y = i * 4 % 128, j * 4 % 128
        bottom = spill.get(p, voids[p][0] if p in voids else z)
        if layer == "water":
            bottom = 0
        material = 31 if k == "desert" else 2
        done = 0
        for power in range(7, -1, -1):
            size = 1 << power
            if bottom & size:
                place(
                    f"base{material}_{size}",
                    make([[0, 0, 0, 3, 3, size - 1, material]]),
                    4 * i,
                    4 * j,
                    done,
                    "stratum",
                )
                done += size
        if p in voids:
            floor, top = voids[p]
            spans.append([x, y, floor, x + 3, y + 3, floor, 44])
            spans.append([x, y, top + 1, x + 3, y + 3, z - 1, 1])
            if p in crystals:
                spans.extend(
                    [
                        [x, y, floor + 1, x + 1, y + 1, floor + 2, 43],
                        [x, y, floor + 3, x, y, floor + 3, 42],
                        [x + 2, y + 1, top - 1, x + 2, y + 1, top, 2],
                    ]
                )
        if layer != "terrain":
            c = {"stream": 12, "marsh": 34, "water": 12, "lake": 12, "cascade": 13}[
                layer
            ]
            spans.append([x, y, bottom, x + 3, y + 3, z, c])
            if p in spill and layer != "stream":
                for u in range(4):
                    spans.append([x + u, y, bottom, x + u, y, z, 13 if u % 3 else 12])
                    for k in range(bottom + 1, z, 7):
                        start = k + (u + 2 * i) % 4
                        if start <= z:
                            spans.append(
                                [x + u, y, start, x + u, y, min(z, start + 2), 14]
                            )
                spans.append([x, y, bottom, x + 3, y, bottom + 1, 5])
            elif p in banks_foam:
                spans.extend(
                    [[x, y + 1, z, x + 3, y + 3, z, 14], [x, y, z, x + 1, y, z, 5]]
                )
            elif rng.random() < 0.38:
                spans.append(
                    [x + 1, y + 1, z, x + 2, y + 1, z, 37 if layer == "marsh" else 13]
                )
        else:
            c = rng.choice(
                {
                    "swamp": [6, 7, 45],
                    "desert": [30, 30, 10],
                    "beach": [33, 10, 33],
                    "forest": [6, 7, 7],
                    "meadow": [8, 9],
                    "alpine": [2, 3, 3],
                }[k]
            )
            if k == "alpine" and z >= req.get("mountains", {}).get("snow", 80):
                c = 5
            if p in path:
                c = 44
            spans.append([x, y, z, x + 3, y + 3, z, c])

    report["liquids"] = []
    for (i, j, k), boxes in chunks.items():
        node = place(f"{k}_{i}_{j}", make(boxes), 128 * i, 128 * j, 0, k)
        if k in ("lake", "cascade", "stream"):
            report["liquids"].append(node)
    if "plants" not in req:
        return 0
    conf = req["plants"]
    count = integer(conf.get("count", max(1, w * d // 240)), 1, 3000)
    available = set(conf.get("species", set().union(*HABITATS.values())))
    require(
        available and available <= set().union(*HABITATS.values()),
        "unknown biome resource",
    )
    rng = Random(seed + 3720)
    candidates = list(types)
    rng.shuffle(candidates)
    occupied = set()
    plants = {}
    total = 0
    canopy = 0
    # Try a few larger silhouettes before small props consume the clearings.
    priority = []
    for kind in ("megalith", "palm", "willow", "deadwood", "mushroom"):
        if kind in available:
            priority.extend((p, kind) for p in candidates if kind in choices[types[p]])
    attempts = priority + [(p, None) for p in candidates]
    if eco:
        attempts = []
        strata = {
            "canopy": ("oak", "birch", "maple", "fir", "palm", "willow"),
            "understory": ("shrub", "deadwood", "cactus", "reeds"),
            "ground": ("flowers", "mushroom", "boulder", "megalith"),
        }
        for layer, kinds in strata.items():
            for p in candidates:
                options = [
                    s for s in choices[types[p]] if s in available and s in kinds
                ]
                if options:
                    attempts.append((p, rng.choice(options)))
    for (i, j), preferred in attempts:
        if eco:
            layer = next(key for key, val in strata.items() if preferred in val)
            if layer != "ground" and eco["layers"][layer] >= max(1, count // 3):
                continue
        if (
            not eco
            and preferred
            and summary["counts"][preferred] >= min(3, count // 12)
        ):
            continue
        if total >= count:
            break
        p = i, j
        k = types[p]
        allowed = [s for s in choices[k] if s in available]
        if (
            not allowed
            or p in water
            or p in reserve
            or rng.randrange(100) >= density[k]
        ):
            continue
        kind = preferred or rng.choice(allowed)
        variant = rng.randrange(2)
        if (kind, variant) not in plants:
            plants[kind, variant] = flora(kind, variant)
        spec = plants[kind, variant]
        a, b, c = spec["size"]
        x, y = i * 4 + 2 - a // 2, j * 4 + 2 - b // 2
        z = heights[p] + 1
        cells = {
            (u, v)
            for u in range(x // 4, (x + a - 1) // 4 + 1)
            for v in range(y // 4, (y + b - 1) // 4 + 1)
        }
        if (
            x < 0
            or y < 0
            or x + a > w
            or y + b > d
            or cells & occupied
            or cells & reserve
            or any(q in water for q in cells)
        ):
            continue
        # Test actual branch and root heights on the quantized terrain.
        if any(
            heights[u, v] >= z + low
            for X, Y, low, U, V, _, _ in spec["boxes"]
            for u in range((x + X) // 4, (x + U) // 4 + 1)
            for v in range((y + Y) // 4, (y + V) // 4 + 1)
        ):
            continue
        if eco:
            eco["layers"][layer] += 1
        occupied.update(cells)
        place(kind + str(variant), spec, x, y, z, kind)
        report["resources"].setdefault(k, Counter())[kind] += 1
        total += 1
        canopy = max(canopy, z + c - 1)
    summary["plants"] = dict(requested=count, placed=total)
    return canopy


def verify(report, placed, models, columns, eco=None):
    cache = {}
    water = {}
    for name in report["liquids"]:
        node = placed[name]
        x, y, z = node["at"]
        for (u, v), bits in columns(models, cache, node["asset"], 0).items():
            water[x + u, y + v] = bits << z
    if eco:
        for (x, y, z), (u, v, w) in eco["edges"]:
            mask = ((1 << (z - w + 1)) - 1) << w
            require(
                z >= w
                and abs(u - x) + abs(v - y) == 4
                and all(
                    water.get((x + (u - x) * t // 4, y + (v - y) * t // 4), 0)
                    & (1 << w)
                    for t in range(5)
                )
                and water[x, y] & mask == mask,
                "broken drainage",
            )
        if "settlement" in eco:
            settlement.verify(eco["settlement"], placed, models, columns)
        eco["verified"] = True
    for lake in report["lakes"]:
        x, y, z = lake["center"]
        require(water[x, y] & (1 << z), "missing lake")
        todo = [(x, y)]
        seen = set()
        while todo:
            p = todo.pop()
            if p in seen:
                continue
            seen.add(p)
            for dx, dy in DIRECTIONS:
                q = p[0] + dx, p[1] + dy
                if water[p] & water.get(q, 0) and q not in seen:
                    todo.append(q)
        lake["connectedColumns"] = len(seen)
        require(len(seen) >= lake["columns"], "disconnected lake")
        if "waterfall" in lake:
            a, b, h = lake["waterfall"]["lip"]
            require(
                (a, b) in seen and water[a, b] >> z == (1 << (h - z + 1)) - 1,
                "broken waterfall",
            )
            lake["waterfall"]["connected"] = True
    for cave in report["caves"]:
        x, y, z = cave["entrance"]
        grid = defaultdict(int)
        for node in placed.values():
            if "asset" not in node:
                continue
            a, b, c = node["at"]
            model = models[node["asset"]]
            r = max(model["size"][:2])
            if abs(x - a) > r + 2 or b + r < y - 4 or b - r >= y + cave["length"]:
                continue
            for (u, v), bits in columns(
                models, cache, node["asset"], node["turns"]
            ).items():
                if x - 1 <= a + u <= x and y - 4 <= b + v < y + cave["length"]:
                    grid[a + u, b + v] |= bits << c
        for u in (x - 1, x):
            for v in range(y - 4, y + cave["length"]):
                bits = grid[u, v]
                require(
                    bits & (1 << (z - 1))
                    and not ((bits >> z) & ((1 << cave["clearance"]) - 1)),
                    "blocked cave",
                )
                require(v < y or bits >> (z + cave["clearance"]), "open cave roof")
        cave["verified"] = True
