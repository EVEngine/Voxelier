"""Terrain-scored blocks and shared streets on the watershed grid."""

from collections import defaultdict, Counter
from heapq import heappop, heappush
from evolution import neighbors


def rectangle(x, y, w, d):
    return {(x + i, y + j) for i in range(w) for j in range(d)}


def plan(h, types, water, reserve, pop, place, make, x0, y0):
    nx, ny = (max(p[i] for p in h) + 1 for i in (0, 1))
    if not 20 <= min(nx, ny) or max(nx, ny) > 64:
        raise ValueError("settlement requires 80..256 voxels per side")
    homes = (pop + 4) // 5
    quotas = Counter(
        residential=(homes + 3) // 4,
        market=1,
        gate=1,
        farm=(pop + 39) // 40,
        workshop=(pop + 59) // 60,
    )
    # Compare street alignments at several cut/fill elevations.
    best = None
    for z in range(2, 11):
        docks = [
            (x, 3)
            for x in range(2, nx - 3)
            if all(p not in water and abs(h[p] - z) <= 3 for p in rectangle(x, 3, 3, 1))
        ]
        if not docks:
            continue
        for dx in range(5):
            for dy in range(5):
                lots = []
                for x in range(1 + dx, nx - 4, 5):
                    for y in range(5 + dy, ny - 4, 5):
                        inside = rectangle(x, y, 4, 4)
                        if any(
                            p in water or abs(h[p] - z) > 4 or types[p] == "swamp"
                            for p in inside
                        ):
                            continue
                        ring = rectangle(x - 1, y - 1, 6, 6) - inside
                        if any(
                            (p in water and h[p] >= z) or abs(h[p] - z) > 5
                            for p in ring
                        ):
                            continue
                        soil = sum(types[p] in ("forest", "meadow") for p in inside)
                        cost = (
                            sum(abs(h[p] - z) for p in inside)
                            + sum(p in water for p in ring) * 3
                        )
                        lots.append((x, y, cost, soil))
                if len(lots) < sum(quotas.values()):
                    continue
                chosen = []
                for kind in ("farm", "market", "gate", "workshop", "residential"):
                    for _ in range(quotas[kind]):

                        def rank(lot):
                            x, y, cost, soil = lot
                            bias = {
                                "farm": -soil * 2,
                                "market": abs(x - nx // 2) + abs(y - ny // 2),
                                "gate": -2 * y,
                                "workshop": y,
                                "residential": 0,
                            }[kind]
                            if kind == "residential":
                                bias = abs(x - mx) + abs(y - my)
                            return cost + bias

                        pool = [l for l in lots if kind != "farm" or l[3] >= 8]
                        if not pool:
                            break
                        lot = min(pool, key=rank)
                        lots.remove(lot)
                        x, y, cost, soil = lot
                        if kind == "market":
                            mx, my = x, y
                        chosen.append((kind, x, y, cost))
                if len(chosen) != sum(quotas.values()):
                    continue
                dock = min(
                    docks,
                    key=lambda p: abs(p[0] - mx)
                    + sum(abs(h[q] - z) for q in rectangle(*p, 3, 1)),
                )
                score = sum(
                    c + abs(x - mx) + abs(y - my) for _, x, y, c in chosen
                ) + abs(dock[0] - mx)
                if best and best[0] <= score:
                    continue
                roads = connect(h, water, z, chosen, dock)
                if roads:
                    best = score, z, chosen, dock, roads
    if not best:
        raise ValueError("no connected settlement fits this terrain and population")
    _, z, lots, dock, roads = best
    plots = set().union(*(rectangle(x, y, 4, 4) for _, x, y, _ in lots))
    for p in plots | roads:
        if p not in water:
            h[p] = z
        reserve.add(p)
    decks = defaultdict(list)
    blocks = []
    buildings = []

    def box(x, y, a, u, v, b, color):
        decks[layer if layer in ("streets", "residential", "farm") else "civic"].append(
            [x, y, a, u, v, b, color]
        )

    def entry(kind, x, y, px, py):
        buildings.append(
            dict(
                kind=kind,
                block=len(blocks) - 1,
                door=[x0 + x, y0 + y, z + 1],
                street=[x0 + px, y0 + py, z + 1],
            )
        )

    layer = "streets"
    for i, j in sorted(roads):
        x, y = i * 4, j * 4
        bridge = (i, j) in water
        box(x, y, z + 1, x + 3, y + 3, z + 1, 16 if bridge else 44)
        if bridge:
            box(x, y + 2, z + 1, x + 3, y + 2, z + 1, 15)
        else:
            a, b = (i * 5 + j * 7) % 3, (j * 3 + i) % 4
            box(x + a, y + b, z + 1, x + a + 1, y + b, z + 1, 3)
            box(x + 3, y + (b + 2) % 4, z + 1, x + 3, y + (b + 2) % 4, z + 1, 4)
        if bridge and h[i, j] < z:
            box(x, y, h[i, j] + 1, x, y, z, 15)
    layer = "port"
    x = dock[0] * 4
    blocks.append(dict(zone=layer, land=[x0 + x, y0, 12, 12]))
    box(x, 0, z + 1, x + 11, 3, z + 1, 16)
    box(x + 4, 4, z + 1, x + 7, 11, z + 1, 16)
    for a, b in ((0, 0), (11, 0), (4, 8), (7, 8)):
        box(x + a, b, 1, x + a, b, z + 2, 15)
    box(x + 1, 1, z + 2, x + 2, 2, z + 3, 31)
    entry(layer, x + 6, 11, x + 6, 12)
    remaining = homes
    for layer, i, j, cost in lots:
        x, y = i * 4, j * 4
        blocks.append(
            dict(zone=layer, land=[x0 + x, y0 + y, 16, 16], suitabilityCost=cost)
        )
        box(x, y, z + 1, x + 15, y + 15, z + 1, 8 if layer == "residential" else 10)
        if layer == "residential":
            for k in range(min(remaining, 4)):
                a = x + 8 * (k % 2)
                b = y + 8 * (k // 2)
                face = b + 7 if k >= 2 else b
                top = z + 7 + (i + j + k) % 3
                box(a + 1, b, z + 2, a + 6, b + 7, top, 23)
                for u in (1, 6):
                    box(a + u, face, z + 2, a + u, face, top, 15)
                box(a + 1, face, top - 1, a + 6, face, top - 1, 16)
                box(a + 1, b + 3, z + 3, a + 6, b + 4, z + 4, 25)
                box(a + 3, face, z + 2, a + 4, face, z + 5, 15)
                for u in (2, 5):
                    box(a + u, face, z + 4, a + u, face, z + 5, 25)
                for t in range(4):
                    box(
                        a + t,
                        b,
                        top + t + 1,
                        a + 7 - t,
                        b + 7,
                        top + t + 1,
                        22 if (i + k) % 3 else 31,
                    )
                box(a + 5, b + 4, top + 2, a + 5, b + 4, top + 5, 2)
                entry("house", a + 3, face, a + 3, face + (1 if k >= 2 else -1))
                remaining -= 1
        else:
            if layer == "farm":
                for u in range(1, 16, 2):
                    box(x + u, y + 1, z + 2, x + u, y + 14, z + 3, u % 3 + 19)
            elif layer == "market":
                for u in (0, 10):
                    for v in (1, 10):
                        box(x + u, y + v, z + 2, x + u + 5, y + v + 3, z + 3, 16)
                        for a in range(6):
                            box(
                                x + u + a,
                                y + v,
                                z + 6,
                                x + u + a,
                                y + v + 4,
                                z + 6,
                                23 if a % 2 else (22 if u else 19),
                            )
                        for a in (0, 5):
                            box(x + u + a, y + v, z + 4, x + u + a, y + v, z + 5, 15)
            elif layer == "gate":
                for u in (0, 10):
                    box(x + u, y + 4, z + 2, x + u + 5, y + 11, z + 13, 3)
                    for v in (4, 7, 10):
                        box(x + u, y + v, z + 14, x + u + 5, y + v + 1, z + 15, 2)
                    for v in (4, 11):
                        box(x + u + 2, y + v, z + 6, x + u + 3, y + v, z + 9, 1)
                        box(x + u, y + v, z + 12, x + u + 5, y + v, z + 12, 2)
                    box(x + u + 2, y + 7, z + 14, x + u + 2, y + 7, z + 20, 15)
                    box(x + u + 3, y + 7, z + 18, x + u + 5, y + 7, z + 20, 22)
                box(x + 6, y, z + 1, x + 9, y + 15, z + 1, 44)
                box(x + 6, y + 4, z + 9, x + 9, y + 11, z + 12, 2)
            else:
                box(x + 2, y, z + 2, x + 13, y + 11, z + 8, 2)
                box(x + 6, y, z + 2, x + 9, y, z + 6, 16)
                for t in range(6):
                    box(x + 2 + t, y, z + 9 + t, x + 13 - t, y + 11, z + 9 + t, 15)
                box(x + 10, y + 8, z + 10, x + 11, y + 9, z + 17, 1)
            entry(layer, x + 8, y, x + 8, y - 1)
    nodes = {}
    for key, boxes in decks.items():
        nodes[key] = place("district_" + key, make(boxes), 0, 0, 0, key)
    return dict(
        population=pop,
        capacity=homes * 5,
        blocks=blocks,
        buildings=buildings,
        nodes=nodes,
        roads=[[x0 + 4 * i, y0 + 4 * j, z + 1] for i, j in sorted(roads)],
        bridges=len(roads & water.keys()),
    )


def connect(h, water, z, lots, dock):
    blocked = set()
    rings = []
    for _, x, y, _ in lots:
        plot = rectangle(x, y, 4, 4)
        blocked.update(plot)
        rings.append(rectangle(x - 1, y - 1, 6, 6) - plot)
    roads = rectangle(*dock, 3, 1)
    for ring in rings:
        if not ring & roads:
            queue = [(0, min(ring))]
            prev = {min(ring): None}
            dist = {min(ring): 0}
            while queue:
                cost, p = heappop(queue)
                if cost != dist[p]:
                    continue
                if p in roads:
                    while p:
                        roads.add(p)
                        p = prev[p]
                    break
                for q in neighbors(h, p):
                    if (
                        q in blocked
                        or q[1] < 3
                        or abs(h[q] - z) > 5
                        or (q in water and h[q] >= z)
                    ):
                        continue
                    d = cost + 1 + abs(h[q] - z) + 8 * (q in water)
                    if d < dist.get(q, 10**9):
                        dist[q] = d
                        prev[q] = p
                        heappush(queue, (d, q))
            else:
                return None
        roads.update(ring)
    return roads


def verify(report, placed, models, columns):
    occupied = {}
    cache = {}
    for zone, key in report["nodes"].items():
        node = placed[key]
        x, y, z = node["at"]
        occupied[zone] = {
            (x + i, y + j): bits << z
            for (i, j), bits in columns(models, cache, node["asset"], 0).items()
        }
    streets = occupied["streets"]
    start = report["roads"][0]
    z = start[2]
    reached = set()
    pending = [tuple(start[:2])]
    while pending:
        p = pending.pop()
        if p in reached or not streets[p] & (1 << z):
            continue
        reached.add(p)
        pending.extend(neighbors(streets, p))
    if len(reached) != 16 * len(report["roads"]):
        raise ValueError("disconnected street geometry")
    for b in report["buildings"]:
        x, y, k = b["door"]
        u, v, w = b["street"]
        zone = report["blocks"][b["block"]]["zone"]
        model = occupied.get(zone, occupied["civic"])
        if zone == "gate":
            if (x, y + 16) not in reached or any(
                (model.get((x + i, y + j), 0) >> z) & 127 != 1
                for i in range(-2, 2)
                for j in range(16)
            ):
                raise ValueError("blocked gate passage")
            report["gateClear"] = True
        if not (
            (u, v) in reached
            and abs(x - u) + abs(y - v) == 1
            and k == w == z
            and model.get((x, y), 0) & (1 << z)
        ):
            raise ValueError("disconnected entrance")
    report["verifiedEntrances"] = len(report["buildings"])
