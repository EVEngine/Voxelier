"""Rainfall routing and settlement on a four-voxel cell grid."""

from collections import Counter, deque
from heapq import heappush, heappop
from random import Random


def neighbors(h, p):
    x, y = p
    for q in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
        if q in h:
            yield q


def drainage(h):
    # Priority flood from the coast. A settled parent always precedes its tributaries.
    queue = []
    parent = {}
    level = {}
    for p in h:
        if p[1] == 2:
            level[p] = 0
            parent[p] = None
            heappush(queue, (0, 0, p))
    order = []
    while queue:
        z, d, p = heappop(queue)
        order.append(p)
        for q in sorted(neighbors(h, p), key=h.get):
            if q in parent or q[1] < 3:
                continue
            parent[q] = p
            level[q] = max(z, h[q])
            heappush(queue, (level[q], d + 1, q))
    flow = dict.fromkeys(parent, 1)
    for p in reversed(order):
        if parent[p]:
            flow[parent[p]] += flow[p]
    return order, parent, level, flow


def evolve(h, types, water, reserve, cfg, seed, integer):
    if not isinstance(cfg, dict) or cfg.keys() - {
        "iterations",
        "catchment",
        "blend",
        "sites",
        "population",
    }:
        raise ValueError("invalid evolution options")
    rounds = integer(cfg.get("iterations", 4), 0, 20)
    threshold = integer(cfg.get("catchment", 45), 2, len(h))
    radius = integer(cfg.get("blend", 2), 0, 5)
    if min(max(p[i] for p in h) for i in range(2)) < 7:
        raise ValueError("evolution requires at least 32x32 voxels")
    water.clear()
    for p in h:
        if p[1] < 3:
            h[p] = 0
            water[p] = "stream"
        else:
            h[p] = max(2, h[p])
    removed = deposited = 0
    for _ in range(rounds):
        order, parent, level, flow = drainage(h)
        load = Counter()
        for p in reversed(order):
            q = parent[p]
            if not q:
                continue
            capacity = min(8, max(0, h[p] - h[q]) * int(flow[p] ** 0.5))
            if load[p] < capacity and h[p] > 2 and flow[p] >= 3:
                h[p] -= 1
                load[p] += 1
                removed += 1
            elif load[p] > capacity and h[p] < 249:
                h[p] += 1
                load[p] -= 1
                deposited += 1
            load[q] += load[p]
    order, parent, level, flow = drainage(h)
    channels = {}
    lakes = set()
    for p in order:
        q = parent[p]
        if q and level[p] > h[p] and flow[p] >= threshold:
            lakes.add(p)
        if q and flow[p] >= threshold:
            channels[p] = q
    # Expand a pond only from a channel with enough upstream rainfall.
    fringe = deque(sorted(lakes))
    while fringe:
        p = fringe.popleft()
        for q in neighbors(h, p):
            if (
                q not in lakes
                and q in level
                and level[q] == level[p]
                and h[q] < level[q]
            ):
                lakes.add(q)
                fringe.append(q)
    for p in sorted(lakes):
        while parent[p] and p not in channels:
            channels[p] = parent[p]
            p = parent[p]
    if not channels:
        raise ValueError("no drainage reaches catchment threshold")
    for p in order:
        if p in channels:
            h[p] = max(h[channels[p]], level[p] - 1)
            water[p] = "stream"
    for p in channels:
        for q in neighbors(h, p):
            if q not in water:
                h[q] = max(h[q], h[p] + 1)
    rng = Random(seed + 781)
    original = types.copy()
    mixed = 0
    for x, y in h:
        p = x, y
        if p in water:
            continue
        samples = [
            original[x + i, y + j]
            for i in range(-radius, radius + 1)
            for j in range(-radius, radius + 1)
            if (x + i, y + j) in h
            and (x + i, y + j) not in water
            and abs(i) + abs(j) <= radius
        ]
        if len(set(samples)) > 1:
            mixed += 1
            types[p] = rng.choice(samples)
        if (
            types[p] == "swamp"
            and h[p] <= 2
            and any(q in water and water[q] == "stream" for q in neighbors(h, p))
        ):
            water[p] = "marsh"
    report = dict(
        eroded=removed,
        deposited=deposited,
        exported=removed - deposited,
        transitionCells=mixed,
        basinCells=len(lakes),
        channels=[[list(p), list(q)] for p, q in channels.items()],
        mouths=sum(q[1] == 2 for q in channels.values()),
        layers=Counter(),
    )
    return report


def buildings(kind):
    if kind == "port":
        return [[0, 0, 2, 5, 14, 2, 16], [0, 11, 2, 11, 14, 2, 16]] + [
            [x, y, 2 if y == 14 else 0, x, y, 3, 15] for x in (0, 5) for y in (0, 7, 14)
        ]
    if kind == "farm":
        return [[0, 0, 0, 15, 11, 0, 16]] + [
            [x, 1, 1, x, 10, 1 + x % 3, 21 if x % 4 else 20] for x in range(1, 16, 2)
        ]
    boxes = [[0, 0, 0, 19, 15, 0, 44]]
    for x, y in [(1, 1), (11, 2), (4, 9)]:
        boxes.extend(
            [
                [x, y, 1, x + 6, y + 4, 6, 23],
                [x + 3, y, 1, x + 4, y, 4, 15],
                [x + 1, y, 3, x + 1, y, 4, 25],
                [x + 5, y + 2, 6, x + 5, y + 2, 11, 2],
            ]
        )
        for i in range(4):
            boxes.append([x - 1 + i, y - 1, 7 + i, x + 7 - i, y + 5, 7 + i, 22])
    return boxes


def settle(h, types, water, reserve, options, place, make, x0, y0):
    if (
        not isinstance(options, list)
        or len(set(options)) != len(options)
        or set(options) - {"town", "farm", "port"}
    ):
        raise ValueError("invalid settlement sites")
    dist = dict.fromkeys(water, 0)
    queue = deque(water)
    while queue:
        p = queue.popleft()
        for q in neighbors(h, p):
            if q not in dist:
                queue.append(q)
                dist[q] = dist[p] + 1
    sites = {}
    for kind in ("port", "town", "farm"):
        if kind not in options:
            continue
        w, d = {"town": (5, 4), "farm": (4, 3), "port": (3, 2)}[kind]
        best = None
        for x, y in h:
            port = kind == "port"
            if port and y != 3:
                continue
            cells = {(x + i, y + j) for i in range(w) for j in range(d)}
            if any(
                p not in h or p in water or p in reserve or types[p] == "swamp"
                for p in cells
            ):
                continue
            levels = sorted(h[p] for p in cells)
            grade = levels[-1] - levels[0]
            if grade > 3 or (port and levels[0] != 2):
                continue
            z = 2 if port else levels[len(levels) // 2]
            if any(h[q] >= z for p in cells for q in neighbors(h, p) if q in water):
                continue
            cost = sum(abs(h[p] - z) for p in cells)
            near = min(dist[p] for p in cells)
            poor = sum(types[p] not in ("meadow", "forest") for p in cells)
            if kind == "farm" and (poor > len(cells) // 2 or near > 6):
                continue
            score = cost * 4 + grade * 5 + near * 2 + (poor if not port else 0)
            if port:
                score += min((abs(x - i) for i, j in water if j == 3), default=0)
            if best is None or score < best[0]:
                best = score, x, y, z, cells, grade, near, cost
        if best is None:
            raise ValueError("no suitable site for " + kind)
        score, x, y, z, cells, grade, near, cost = best
        for p in cells:
            h[p] = z
            reserve.update(neighbors(h, p))
        reserve.update(cells)
        a, b, c = 4 * x, 4 * y, z + 1
        if kind == "port":
            b, c = 0, 1
            # Extend the deck over the quay from the tidal edge.
        node = place(kind, make(buildings(kind)), a, b, c, kind)
        sites[kind] = dict(
            instance=node,
            at=[x0 + a, y0 + b, c],
            land=[x0 + 4 * x, y0 + 4 * y, 4 * w, 4 * d],
            grade=grade,
            waterDistance=near,
            earthwork=cost,
            score=score,
        )
    return sites
