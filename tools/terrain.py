"""Elevation-aware street planning on landing tiles and graded connectors."""

import heapq
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import count

from streets import DIRECTIONS


def subtract(box, cut):
    """Subtract an inclusive cuboid while preserving the recipe's paint order."""
    a = list(box[:3])
    b = list(box[3:6])
    if any(a[i] > cut[i + 3] or b[i] < cut[i] for i in range(3)):
        return [box]
    pieces = []
    for i in range(3):
        if a[i] < cut[i]:
            end = b.copy()
            end[i] = cut[i] - 1
            pieces.append(a + end + [box[6]])
            a[i] = cut[i]
        if b[i] > cut[i + 3]:
            start = a.copy()
            start[i] = cut[i + 3] + 1
            pieces.append(start + b + [box[6]])
            b[i] = cut[i + 3]
    return pieces


def solve(doc, placed, models, req, columns, rotate, add, coord, ident):
    n = req["pitch"]
    cfg = req["terrain"]
    clear = req.get("clearance", 6)
    if (
        type(n) != int
        or n % 2
        or not 6 <= n <= 16
        or type(clear) != int
        or not 3 <= clear <= 32
    ):
        raise ValueError("terrain requires even pitch 6..16 and clearance 3..32")
    h = n // 2
    prefix = ident(req["key"])
    assets = dict(doc["assets"])
    nodes = dict(doc["nodes"])
    sx, sy, sz = doc["size"]
    ground = set(cfg["ground"])
    excavate = set(cfg.get("excavate", []))
    if not ground <= assets.keys():
        raise ValueError("unknown ground asset")
    for name in excavate:
        if (
            name not in nodes
            or "asset" not in nodes[name]
            or "boxes" not in assets[nodes[name]["asset"]]
            or placed[name]["turns"]
        ):
            raise ValueError("excavation needs an explicit unrotated box instance")
    colors = req["colors"]
    for key in ("main", "border", "ramp", "stairs", "tunnel", "deck", "post"):
        if type(colors[key]) != int or not 1 <= colors[key] <= len(doc["palette"]):
            raise ValueError("invalid terrain color " + key)
    points = {}
    for name, ref in req["entrances"].items():
        ident(name)
        if isinstance(ref, dict):
            base = placed[ref["target"]]
            local = assets[base["asset"]]["anchors"][ref["anchor"]]
            points[name] = add(base["at"], rotate(local, base["turns"]))
        else:
            points[name] = coord(ref)
    if not 2 <= len(points) <= 128 or not 1 <= len(req["links"]) <= 128:
        raise ValueError("invalid terrain network size")
    x0, y0, _ = next(iter(points.values()))
    if any((x - x0) % n or (y - y0) % n for x, y, z in points.values()):
        raise ValueError("entrance off terrain lattice")
    lo = min(p[2] for p in points.values())
    hi = max(p[2] for p in points.values())
    if lo < 0 or hi + clear > sz:
        raise ValueError("invalid elevation")
    grid = {}
    land = {}
    dig = {}
    cache = {}
    total = 0
    for name, node in placed.items():
        if "asset" not in node:
            continue
        key = node["asset"]
        x, y, z = node["at"]
        total += len(models[key]["xyz"]) // 4
        if total > 32000000 or not 0 <= z < sz:
            raise ValueError("invalid world size or height")
        for (u, v), bits in columns(models, cache, key, node["turns"]).items():
            pos = x + u, y + v
            mask = bits << z
            if grid.get(pos, 0) & mask:
                raise ValueError(f"overlapping source geometry at {name} {pos}")
            grid[pos] = grid.get(pos, 0) | mask
            if key in ground or name in excavate:
                land[pos] = land.get(pos, 0) | mask
            if name in excavate:
                dig[pos] = dig.get(pos, 0) | mask
    dirs = [(n * a, n * b) for a, b in DIRECTIONS]

    def move(p, f, k=1, dz=0):
        dx, dy = dirs[f]
        return p[0] + dx * k, p[1] + dy * k, p[2] + dz

    @lru_cache(maxsize=50000)
    def base(p):
        x, y, z = p
        if x < h or y < h or x + h > sx or y + h > sy or not lo <= z <= hi:
            return None
        levels = set()
        cutting = False
        volume = ((1 << clear) - 1) << z
        for i in range(x - h, x + h):
            for j in range(y - h, y + h):
                pos = i, j
                bits = grid.get(pos, 0)
                if bits & volume:
                    if bits & volume & ~dig.get(pos, 0):
                        return None
                    cutting = True
                foot = (bits & ((1 << z) - 1)).bit_length()
                if foot and not land.get(pos, 0) & (1 << (foot - 1)):
                    return None
                levels.add(foot)
        if len(levels) != 1:
            return None
        floor = levels.pop()
        if z - floor > 200:
            return None
        if cutting:
            if floor != z:
                return None
            return "tunnel", floor
        return ("viaduct" if floor < z else "main"), floor

    for name, p in points.items():
        if base(p) is None or base(p)[0] != "main":
            raise ValueError(f"entrance {name} needs clear supported ground at {p}")
    flats = defaultdict(set)
    grades = {}
    levels = defaultdict(set)
    paths = []
    expanded = 0
    serial = count()

    def open_at(p):
        if p[:2] in grades or base(p) is None:
            return False
        return all(
            z == p[2] or abs(z - p[2]) >= clear + 1 for z in levels.get(p[:2], ())
        )

    @lru_cache(maxsize=50000)
    def grade_floor(p, dz, f):
        # Sample each transverse strip instead of assuming level ground beneath the slope.
        x, y, z = p
        floors = []
        for i in range(n):
            k = i if f in (0, 1) else n - 1 - i
            level = z + round(dz * i / (n - 1))
            row = set()
            for j in range(1, n - 1):
                u, v = (k, j) if f % 2 == 0 else (j, k)
                pos = x - h + u, y - h + v
                bits = grid.get(pos, 0)
                if bits >> level & ((1 << clear) - 1):
                    return None
                foot = (bits & ((1 << level) - 1)).bit_length()
                if level - foot > 200 or (
                    foot and not land.get(pos, 0) & (1 << (foot - 1))
                ):
                    return None
                row.add(foot)
            if len(row) != 1:
                return None
            floors.append(row.pop())
        return tuple(floors)

    def search(a, b, mode):
        nonlocal expanded
        # Every turn and entrance occupies a level landing. Slopes span the intervening tile.
        rises = [0, 1, -1, 2, -2] if mode == "road" else [0, 1, -1, 2, -2, 3, -3, 4, -4]

        def estimate(p):
            return (
                max(
                    (abs(p[0] - b[0]) + abs(p[1] - b[1])) // n,
                    abs(p[2] - b[2]) * 2 // max(rises),
                )
                * 10
            )

        costs = {a: 0}
        prev = {}
        queue = [(estimate(a), 0, next(serial), a)]
        while queue:
            _, g, _, p = heapq.heappop(queue)
            if costs[p] != g:
                continue
            expanded += 1
            if expanded > 75000:
                raise ValueError("terrain search budget exceeded")
            if p == b:
                path = [p]
                while p in prev:
                    p = prev[p]
                    path.append(p)
                return path[::-1]
            for f in range(4):
                for dz in rises:
                    q = move(p, f, 2 if dz else 1, dz)
                    if not open_at(q):
                        continue
                    style, floor = base(q)
                    cost = 10 + dict(main=0, tunnel=5, viaduct=3)[style]
                    if dz:
                        mid = move(p, f)
                        if (
                            mid[:2] in levels
                            or mid[:2] in grades
                            or grade_floor(mid, dz, f) is None
                        ):
                            continue
                        cost += 15 + (4 if abs(dz) > 2 else 0)
                    score = g + cost
                    if score >= costs.get(q, float("inf")):
                        continue
                    # Do not reuse a column or turn back across a pending incline.
                    at = p
                    conflict = False
                    while at in prev:
                        last = prev[at]
                        occupied = [last[:2]]
                        if last[2] != at[2]:
                            occupied.append(
                                ((last[0] + at[0]) // 2, (last[1] + at[1]) // 2)
                            )
                        if q[:2] in occupied or (dz and mid[:2] in occupied):
                            conflict = True
                            break
                        at = last
                    if conflict:
                        continue
                    prev[q] = p
                    costs[q] = score
                    heapq.heappush(queue, (score + estimate(q), score, next(serial), q))
        raise ValueError(f"no terrain path from {a} to {b}")

    for link in req["links"]:
        start, end = link["from"], link["to"]
        mode = link.get("mode", "road")
        if mode not in ("road", "foot") or points[start] == points[end]:
            raise ValueError("invalid terrain link")
        a, b = points[start], points[end]
        if not open_at(a) or not open_at(b):
            raise ValueError("entrance blocked by another route")
        path = search(a, b, mode)
        for p, q in zip(path, path[1:]):
            dz = q[2] - p[2]
            f = dirs.index(
                ((q[0] - p[0]) // (2 if dz else 1), (q[1] - p[1]) // (2 if dz else 1))
            )
            flats[p].add(f)
            flats[q].add((f + 2) % 4)
            levels[p[:2]].add(p[2])
            levels[q[:2]].add(q[2])
            if dz:
                mid = move(p, f)
                grades[mid[:2]] = mid, f, dz
        paths.append(dict(source=start, target=end, mode=mode, landings=path))
    if not set(points.values()) <= flats.keys():
        raise ValueError("unlinked entrance")
    cuts = defaultdict(list)
    generated = {}
    extras = []
    report = []

    def emit(p, kind, floor, boxes, **meta):
        if not boxes or len(report) >= 4096:
            raise ValueError("terrain tile limit")
        key = tuple(tuple(b) for b in boxes)
        if key not in generated:
            asset = ident(f"{prefix}_part{len(generated)}")
            if asset in assets:
                raise ValueError("duplicate terrain asset")
            assets[asset] = dict(size=[n, n, max(b[5] for b in boxes) + 1], boxes=boxes)
            generated[key] = asset
            extras.append(asset)
        name = ident(f"{prefix}_{len(report)}")
        if name in placed:
            raise ValueError("duplicate terrain node")
        nodes[name] = dict(asset=generated[key], at=[p[0] - h, p[1] - h, floor])
        report.append(dict(key=name, kind=kind, center=p, **meta))

    for p, faces in sorted(flats.items()):
        x, y, z = p
        kind, floor = base(p)
        d = z - floor
        boxes = []
        color = colors[kind] if kind != "viaduct" else colors["deck"]
        if kind == "tunnel":
            for name in sorted(excavate):
                u, v, w = placed[name]["at"]
                dims = models[placed[name]["asset"]]["size"]
                cut = [
                    x - h - u,
                    y - h - v,
                    z - w,
                    x + h - 1 - u,
                    y + h - 1 - v,
                    z + clear - 1 - w,
                ]
                if all(cut[i] < dims[i] and cut[i + 3] >= 0 for i in range(3)):
                    cuts[name].append(cut)
        if d:
            # Corner columns leave the entire center lane on the lower level clear.
            for i in (0, n - 1):
                for j in (0, n - 1):
                    boxes.append([i, j, 0, i, j, d - 1, colors["post"]])
            boxes.append([0, 0, d - 1, n - 1, n - 1, d - 1, colors["post"]])
        boxes.append([1, 1, d, n - 2, n - 2, d, colors["border"]])
        boxes.append([2, 2, d, n - 3, n - 3, d, color])
        for face in sorted(faces):
            dx, dy = DIRECTIONS[face]
            for a, c in ((1, colors["border"]), (2, color)):
                boxes.append(
                    [
                        0 if dx < 0 else a,
                        0 if dy < 0 else a,
                        d,
                        n - 1 if dx > 0 else n - a - 1,
                        n - 1 if dy > 0 else n - a - 1,
                        d,
                        c,
                    ]
                )
        # Paint through the joint after the perpendicular curbs.
        boxes.append(
            [
                2 if 2 not in faces else 0,
                2,
                d,
                n - 3 if 0 not in faces else n - 1,
                n - 3,
                d,
                color,
            ]
        )
        boxes.append(
            [
                2,
                2 if 3 not in faces else 0,
                d,
                n - 3,
                n - 3 if 1 not in faces else n - 1,
                d,
                color,
            ]
        )
        if kind in ("viaduct", "tunnel"):
            for side in range(4):
                if side in faces:
                    continue
                a = 1 if side in (2, 3) else n - 2
                end = d + 1 if d else clear - 1
                u, v, U, V = (a, 1, a, n - 2) if side % 2 == 0 else (1, a, n - 2, a)
                boxes.append([u, v, d + 1, U, V, end, colors["post"]])
                if clear >= 5 and not d:
                    boxes.append([u, v, clear - 2, u, v, clear - 2, colors["ramp"]])
        emit(p, kind, floor, boxes, faces=sorted(faces))

    for mid, f, dz in grades.values():
        rows = grade_floor(mid, dz, f)
        floor = min(rows)
        boxes = []
        kind = "ramp" if abs(dz) <= 2 else "stairs"
        for i in range(n):
            k = i if f in (0, 1) else n - 1 - i
            height = mid[2] + round(dz * i / (n - 1)) - floor
            for a, c in ((1, colors["border"]), (2, colors[kind])):
                x, y, X, Y = (
                    (k, a, k, n - 1 - a) if f % 2 == 0 else (a, k, n - 1 - a, k)
                )
                boxes.append([x, y, rows[i] - floor, X, Y, height, c])
        emit(mid, kind, floor, boxes, face=f, rise=dz, sampledGround=rows)

    for index, (name, volumes) in enumerate(cuts.items()):
        original = assets[nodes[name]["asset"]]
        boxes = original["boxes"]
        for volume in volumes:
            boxes = [piece for b in boxes for piece in subtract(b, volume)]
            if len(boxes) > 50000:
                raise ValueError("excavation complexity limit")
        key = ident(f"{prefix}_cut{index}")
        if key in assets or not boxes:
            raise ValueError("invalid excavation")
        assets[key] = dict(original, boxes=boxes)
        nodes[name] = dict(nodes[name], asset=key)
        extras.append(key)
    return (
        dict(doc, assets=assets, nodes=nodes),
        dict(
            terrain=True,
            entrances=points,
            paths=paths,
            clearance=clear,
            pitch=n,
            tiles=report,
            counts=Counter(t["kind"] for t in report),
            crossings=sum(len(v) > 1 for v in levels.values()),
            excavated=sorted(cuts),
            expanded=expanded,
        ),
        extras,
    )


def verify(report, placed, models, columns):
    """Read compiled voxels along every requested centerline, including tunnel headroom."""
    cache = {}
    grid = {}
    n = report["pitch"]
    clear = report["clearance"]
    required = set()
    edges = []
    for path in report["paths"]:
        for p, q in zip(path["landings"], path["landings"][1:]):
            length = n * (2 if p[2] != q[2] else 1)
            dx, dy = (q[0] - p[0]) // length, (q[1] - p[1]) // length
            last = p
            for i in range(length + 1):
                k = i - n // 2 - (1 if dx < 0 or dy < 0 else 0)
                level = p[2] + round((q[2] - p[2]) * min(n - 1, max(0, k)) / (n - 1))
                point = p[0] + i * dx, p[1] + i * dy, level
                if abs(last[2] - level) > 1:
                    raise ValueError("nonwalkable grade")
                required.add(point)
                edges.append((last, point))
                last = point
    wanted = {p[:2] for p in required}
    for node in placed.values():
        if "asset" not in node:
            continue
        x, y, z = node["at"]
        for (u, v), bits in columns(
            models, cache, node["asset"], node["turns"]
        ).items():
            pos = x + u, y + v
            if pos in wanted:
                grid[pos] = grid.get(pos, 0) | (bits << z)
    for x, y, z in required:
        if (grid.get((x, y), 0) >> z) & ((1 << clear) - 1) != 1:
            raise ValueError(f"broken terrain surface or blocked headroom at {(x,y,z)}")
    graph = defaultdict(set)
    for a, b in edges:
        graph[a].add(b)
        graph[b].add(a)
    todo = [next(iter(report["entrances"].values()))]
    seen = set()
    while todo:
        p = todo.pop()
        if p not in seen:
            seen.add(p)
            todo.extend(graph[p] - seen)
    if not set(report["entrances"].values()) <= seen:
        raise ValueError("disconnected terrain entrances")
    report.update(verifiedSurfaceCells=len(seen), reachable=len(report["entrances"]))
