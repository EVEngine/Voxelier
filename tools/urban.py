"""Fortified river borough between two surveyed road surfaces."""

from collections import defaultdict
from math import sin
from random import Random


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def build(doc, req, ident, recipe, integer):
    cfg = req["urban"]
    need(
        req.keys() <= {"urban", "seed", "key", "area"}
        and cfg.keys() <= {"population", "links", "coast", "river", "ridge", "sea"},
        "invalid urban options",
    )
    name = ident(req.get("key", "burg"))
    seed = integer(req.get("seed", 0), 0, 2**31 - 1)
    pop = integer(cfg["population"], 1, 500)
    x0, y0, w, d = req["area"]
    need(w == d == 104 and x0 >= 0 and y0 >= 0, "urban area must be 104x104")
    (a, b, c), (u, v, t) = cfg["links"]
    need(
        all(type(i) == int for row in cfg["links"] for i in row)
        and 4 <= y0 - b <= 152
        and 4 <= v - y0 - d <= 250
        and x0 + 3 <= min(a, u)
        and max(a, u) < x0 + w - 3
        and 1 <= min(c, t) <= max(c, t) <= 180,
        "invalid road endpoints",
    )
    states = dict(doc.get("boroughs", {}))
    old = states.get(name)
    profile = dict(req, urban={k: q for k, q in cfg.items() if k != "population"})
    if old:
        need(
            profile == old["profile"] and pop > old["population"],
            "keep the survey and increase population",
        )
    assets = dict(doc["assets"])
    nodes = dict(doc["nodes"])
    result = dict(doc, assets=assets, nodes=nodes, boroughs=states)
    sea = cfg.get("sea")
    if sea is not None:
        need(
            sea.keys() == {"area", "tiles"}
            and 1 <= len(sea["tiles"]) <= 32
            and all(assets[k]["size"] == [64, 64, 1] for k in sea["tiles"]),
            "expected 64x64 water assets",
        )
        X, Y, W, D = sea["area"]
        need(
            all(type(n) == int and n >= 0 for n in sea["area"])
            and W % 64 == D % 64 == 0
            and X <= x0
            and Y <= y0
            and X + W >= x0 + w
            and Y + D >= y0 + d
            and W * D <= 1048576,
            "invalid sea bounds",
        )
        for i in range(0, W, 64):
            for j in range(0, D, 64):
                label = ident(f"{name}_sea{i}_{j}")
                node = dict(
                    asset=sea["tiles"][(i // 64 + 3 * j // 64) % len(sea["tiles"])],
                    at=[X + i, Y + j, 0],
                )
                need(
                    nodes.get(label) == node if old else label not in nodes,
                    "sea tile conflict",
                )
                nodes[label] = node
    rng = Random(seed)

    def line(key, mid, amp, lo, hi):
        phase = rng.random() * 6
        row = cfg.get(
            key, [round(mid + amp * sin(i * 0.34 + phase)) for i in range(26)]
        )
        need(
            len(row) == 26
            and all(type(x) == int and lo <= x <= hi for x in row)
            and all(abs(x - y) <= 1 for x, y in zip(row, row[1:])),
            "invalid " + key + " profile",
        )
        return row

    coast = line("coast", 2, 1, 1, 3)
    river = line("river", 12, 2, 10, 14)
    ridge = line("ridge", 19, 1, 18, 20)
    # The survey lines drive both the height field and the street centerlines.
    height = {}
    wet = set()
    for i in range(26):
        for j in range(26):
            h = (
                3
                + max(0, (min(i, ridge[j]) - coast[j]) // 5)
                + max(0, i - ridge[j]) // 2
            )
            if i < coast[j] or j == river[i]:
                wet.add((i, j))
            height[i, j] = h
    roads = set()

    def trace(points):
        last = None
        for x, y in points:
            if last:
                i, j = last
                while (i, j) != (x, y):
                    if i != x:
                        i += 1 if i < x else -1
                    else:
                        j += 1 if j < y else -1
                    roads.add((i, j))
            roads.add((x, y))
            last = x, y

    axis = 14
    trace([(axis, 0), (axis, 25)])
    for ys in ([5] * 26, [j - 2 for j in river], [j + 2 for j in river], [20] * 26):
        trace([(i, ys[i]) for i in range(4, 22)])
    for xs in ([x + 3 for x in coast], ridge):
        trace([(xs[j], j) for j in range(4, 22)])
    # Fortifications follow the shoreline, with an open carriageway under both arches.
    wall = set()
    for j in range(2, 24):
        wall.update(((coast[j], j), (23, j)))
        if j > 2 and coast[j] != coast[j - 1]:
            wall.add((coast[j - 1], j))
    for j in (2, 23):
        wall.update((i, j) for i in range(coast[j], 24))
    gates = {(axis, 2), (axis, 23)}
    towers = {(coast[j], j) for j in (2, 8, 17, 23)} | {(23, j) for j in (2, 8, 17, 23)}
    rock = {
        size: next(
            (
                key
                for key, spec in assets.items()
                if spec.get("boxes") == [[0, 0, 0, 3, 3, size - 1, 2]]
                and spec.get("size") == [4, 4, size]
            ),
            None,
        )
        for size in (1, 2, 4, 8)
    }
    boxes = []
    path = []

    def box(x, y, z, X, Y, Z, color):
        boxes.append([x, y, z, X, Y, Z, color])

    for (i, j), h in height.items():
        x, y = i * 4, j * 4
        p = i, j
        liquid = p in wet
        z = 1 if i < coast[j] else (h - 2 if liquid else h)
        # Reuse solid stratum tiles from earlier watersheds.
        bottom = int(sea is not None)
        for size, key in rock.items():
            if not (z - int(sea is not None)) & size:
                continue
            if key:
                label = ident(f"{name}_rock{i}_{j}_{size}")
                node = dict(asset=key, at=[x0 + x, y0 + y, bottom])
                need(
                    nodes.get(label) == node if old else label not in nodes,
                    "stratum conflict",
                )
                nodes[label] = node
            else:
                box(x, y, bottom, x + 3, y + 3, bottom + size - 1, 2)
            bottom += size
        box(
            x,
            y,
            z,
            x + 3,
            y + 3,
            z,
            12 if liquid else (10 if i == coast[j] else rng.choice([7, 8, 8, 9])),
        )
        if liquid:
            box(x + 1, y + 2, z, x + 2, y + 2, z, 13)
        if (i == 24 or j in (0, 25)) and i != axis and not liquid and (i + j) % 3 == 0:
            box(x + 1, y + 1, z + 1, x + 1, y + 1, z + 6, 15)
            box(x, y, z + 3, x + 3, y + 3, z + 5, 6)
            box(x + 1, y + 1, z + 6, x + 2, y + 2, z + 8, 7)
        if p in roads:
            box(x, y, h + 1, x + 3, y + 3, h + 1, 16 if liquid else 3)
            box(x + 1, y + 1, h + 1, x + 2, y + 1, h + 1, 15 if liquid else 4)
            path.append([x0 + x, y0 + y, h + 1])
        if p in wall:
            if p in gates:
                box(x - 1, y, h + 8, x + 4, y + 3, h + 10, 2)
                for post in (x - 1, x + 4):
                    box(post, y, h + 1, post, y + 3, h + 7, 2)
                continue
            if p in towers:
                box(x + 1, y + 1, h + 14, x + 1, y + 1, h + 18, 15)
                box(x + 2, y + 1, h + 17, x + 4, y + 1, h + 18, 22)
                box(x, y, z + 1, x + 3, y + 3, h + 11, 2)
                for dx, dy in ((1, 0), (0, 1)):
                    if (i + dx, j + dy) in wall:
                        box(
                            x + 1,
                            y + 1,
                            h + 1,
                            x + 2 + dx * 2,
                            y + 2 + dy * 2,
                            h + 6,
                            2,
                        )
                for r in range(2):
                    box(x + r, y + r, h + 12 + r, x + 3 - r, y + 3 - r, h + 12 + r, 22)
            else:
                base = h + 5 if liquid and j == river[i] else z + 1
                box(x + 1, y + 1, base, x + 2, y + 2, h + 7, 3)
                for dx, dy in ((1, 0), (0, 1)):
                    if (i + dx, j + dy) in wall - gates:
                        box(
                            x + 1,
                            y + 1,
                            max(base, h + 1),
                            x + 2 + dx * 2,
                            y + 2 + dy * 2,
                            h + 6,
                            3,
                        )
                box(x + 1, y + 1, h + 8, x + 2, y + 2, h + 8, 2)

    def approach(start, end, hold):
        # One voxel rise per tread at most. Take a lateral bend on the landing.
        x, y, z = start
        X, Y, Z = end
        need(Y - y >= abs(Z - z) + hold, "insufficient length for approach stairs")
        turn = (Y + y + hold) // 2
        for k in range(y, Y + 1):
            level = (
                round(z + (Z - z) * max(0, k - y - hold) / (Y - y - hold))
                if Y - y > hold
                else z
            )
            l = x if k <= turn else X
            r = X if k >= turn else x
            left, right = min(l, r) - 2, max(l, r) + 1
            box(left, k, level, right, k, level, 16 if k % 5 else 15)
            if k < Y - 24 and k > y + hold and (k - y) % 12 == 0:
                for col in (left, right):
                    if level > 1:
                        box(col, k, 1, col, k, level - 1, 2)

    approach(
        (a - x0, b - y0 + 1, c),
        (axis * 4 + 2, -1, height[axis, 0] + 1),
        min(28, (y0 - b) // 3),
    )

    def put(suffix, origin):
        key = ident(name + "_" + suffix)
        spec = recipe(
            [
                [l - origin[0], k - origin[1], z, r - origin[0], j - origin[1], Z, col]
                for l, k, z, r, j, Z, col in boxes
            ]
        )
        node = dict(asset=key, at=[x0 + origin[0], y0 + origin[1], 0])
        if old:
            before = assets[key]
            need(
                nodes[key] == node
                and before["boxes"] == spec["boxes"][: len(before["boxes"])]
                and before["palette"] == spec["palette"],
                "existing district edited",
            )
        else:
            need(key not in nodes and key not in assets, "district key taken")
        nodes[key] = node
        assets[key] = spec
        boxes.clear()
        return key

    core = put("citadel", (0, b - y0 + 1))
    approach((axis * 4 + 2, d, height[axis, 25] + 1), (u - x0, v - y0 - 1, t), 0)
    span = put("viaduct", (0, d))

    # Append lots in stable order. Every frontage faces a real adjacent street.
    options = []
    for i in range(3, 22):
        for j in range(3, 22):
            cells = {(i + di, j + dj) for di in (0, 1) for dj in (0, 1)}
            if cells & (roads | wet | wall) or i <= max(coast[j : j + 2]):
                continue
            for face, (dx, dy) in enumerate(((0, -1), (1, 0), (0, 1), (-1, 0))):
                adjacent = (
                    i + (1 if dx > 0 or face == 2 else -1 if dx < 0 else 0),
                    j + (1 if dy > 0 or face == 3 else -1 if dy < 0 else 0),
                )
                if dx > 0:
                    adjacent = (i + 2, j)
                if dy > 0:
                    adjacent = (i + 1, j + 2)
                if adjacent not in roads:
                    continue
                z = height[adjacent] + 1
                if max(height[q] for q in cells) >= z:
                    continue
                kind = (
                    "shore"
                    if i <= 7
                    else (
                        "hillside"
                        if i >= 17
                        else "river" if abs(j - river[i]) <= 5 else "inner"
                    )
                )
                options.append((rng.random(), kind, i, j, face, z, cells))
    options.sort()
    buildings = []
    taken = set()
    for _, kind, i, j, face, z, cells in options:
        if taken & cells:
            continue
        taken.update(cells)
        x, y = i * 4, j * 4

        def rotate(l, k):
            for _ in range(face):
                l, k = 7 - k, l
            return x + l, y + k

        def part(l, k, h, r, s, H, col):
            L, K = rotate(l, k)
            R, S = rotate(r, s)
            box(min(L, R), min(K, S), z + h, max(L, R), max(K, S), z + H, col)

        for I, J in sorted(cells):
            box(4 * I, 4 * J, height[I, J] + 1, 4 * I + 3, 4 * J + 3, z, 2)
        top = 5 + len(buildings) % 3
        part(1, 0, 1, 6, 6, top, 23)
        for u1 in (1, 6):
            part(u1, 0, 1, u1, 6, top, 15)
        for q in (1, 6):
            part(q, 2, 2, q, 3, 3, 25)
            part(q, 5, 2, q, 5, 3, 25)
        part(1, 0, top, 6, 0, top, 16)
        part(3, 0, 1, 4, 0, 4, 16)
        for q in (2, 5):
            part(q, 0, 2, q, 0, 3, 25)
        for r in range(4):
            part(0, r, top + 1 + r, 7, 7 - r, top + 1 + r, [22, 16, 22, 2][face])
        part(1, 3, top + 4, 1, 3, top + 6, 2)
        X, Y = rotate(3, -1)
        buildings.append(
            dict(
                zone=kind,
                facing=["south", "east", "north", "west"][face],
                lot=[x0 + x, y0 + y],
                street=[x0 + X, y0 + Y, z],
            )
        )
        if len(buildings) * 5 >= pop:
            break
    need(len(buildings) * 5 >= pop, "insufficient frontage for population")
    homes = put("homes", (0, 0))
    states[name] = dict(profile=profile, population=pop)
    info = dict(
        population=pop,
        retained=((old["population"] + 4) // 5 if old else 0),
        buildings=buildings,
        gates=[[x0 + 4 * i, y0 + 4 * j, height[i, j] + 1] for i, j in sorted(gates)],
        towers=len(towers),
        wallTiles=len(wall),
        links=cfg["links"],
        roads=path,
        assets=[core, span, homes],
    )
    return result, dict(urban=info)


def verify(info, placed, models, columns):
    # Restrict the flood to public right-of-way, never use a roof or nearby land as a shortcut.
    cache = {}
    blocks = defaultdict(int)
    points = set()
    core, span, homes = info["assets"]
    x0 = placed[core]["at"][0]
    y0 = min(y for x, y, z in info["roads"])
    for key in (core, span, homes):
        x, y, z = placed[key]["at"]
        for (i, j), bits in columns(models, cache, key, 0).items():
            p = x + i, y + j
            blocks[p] |= bits
            if key == span or p[1] < y0:
                points.add((*p, bits.bit_length() - 1))
    for x, y, z in info["roads"]:
        for i in range(4):
            for j in range(4):
                need((blocks[x + i, y + j] >> z) & 31 == 1, "blocked urban road")
                points.add((x + i, y + j, z))
    for a, b, c in info["links"]:
        for key, node in placed.items():
            x, y, z = node["at"]
            if (
                "asset" not in node
                or key in info["assets"]
                or c < z
                or max(abs(a - x), abs(b - y)) > 256
            ):
                continue
            if columns(models, cache, node["asset"], node["turns"]).get(
                (a - x, b - y), 0
            ) & (1 << (c - z)):
                break
        else:
            raise ValueError("missing existing road surface")
        points.add((a, b, c))
    pending = [tuple(info["links"][0])]
    seen = set()
    while pending:
        p = pending.pop()
        if p in seen or p not in points:
            continue
        seen.add(p)
        x, y, z = p
        for i, j in ((0, 1), (1, 0), (-1, 0), (0, -1)):
            for dz in (-1, 0, 1):
                pending.append((x + i, y + j, z + dz))
    need(
        seen == points and all(tuple(b["street"]) in seen for b in info["buildings"]),
        "disconnected urban route",
    )
    info["reachable"] = len(seen)
