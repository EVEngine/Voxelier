"""Build a shared street graph, then materialize its edge masks as voxel tiles."""

from collections import Counter, defaultdict
from functools import lru_cache
import heapq
from itertools import count

DIRECTIONS = ((1, 0), (0, 1), (-1, 0), (0, -1))


def tile(pitch, mask, style, depth, colors, length, headroom):
    n = pitch
    h = n // 2
    boxes = []

    def box(x, y, z, X, Y, Z, c):
        boxes.append([x, y, z, X, Y, Z, c])

    width_x = width_y = n
    height = depth + 1
    if style == "bridge":
        span = n * length
        width_x, width_y = (span, n) if mask == 5 else (n, span)

        def beam(a, b, c, d, e, f, color):
            if mask == 5:
                box(a, b, c, d, e, f, color)
            else:
                box(b, a, c, e, d, f, color)

        beam(0, 0, depth, span - 1, n - 1, depth, colors["deck"])
        height = depth + min(4, headroom, 256 - depth)
        for side in (0, n - 1):
            beam(
                0,
                side,
                depth - 1,
                span - 1,
                side,
                height - 1 if height == depth + 1 else depth + 1,
                colors["post"],
            )
            beam(span // 2 - 1, side, 0, span // 2, side, height - 1, colors["post"])
            if height > depth + 2:
                beam(
                    span // 2 - 1,
                    side,
                    height - 1,
                    span // 2,
                    side,
                    height - 1,
                    colors["junction"],
                )
    else:
        width = h
        for w, color in [(width, colors["border"]), (max(1, width - 1), colors[style])]:
            a, b = h - w, h + w - 1
            box(a, a, 0, b, b, 0, color)
            for face, (dx, dy) in enumerate(DIRECTIONS):
                if mask & (1 << face):
                    box(
                        0 if dx < 0 else a,
                        0 if dy < 0 else a,
                        0,
                        n - 1 if dx > 0 else b,
                        n - 1 if dy > 0 else b,
                        0,
                        color,
                    )
        if mask.bit_count() >= 3:
            box(h - 1, h - 1, 0, h, h, 0, colors["junction"])
    anchors = {}
    ports = {}
    for face, (dx, dy) in enumerate(DIRECTIONS):
        if mask & (1 << face):
            name = ("east", "north", "west", "south")[face]
            anchors[name] = [width_x * (1 + dx) // 2, width_y * (1 + dy) // 2, depth]
            ports[name] = dict(face=face, kind="street")
    return dict(
        size=[width_x, width_y, height], boxes=boxes, anchors=anchors, ports=ports
    )


def solve(doc, placed, models, req, columns, rotate, add, coord, ident):
    prefix = ident(req["key"])
    n = req["pitch"]
    terms = req["entrances"]
    links = req["links"]
    if (
        type(n) != int
        or n % 2
        or not 4 <= n <= 32
        or not 2 <= len(terms) <= 128
        or not 1 <= len(links) <= 128
    ):
        raise ValueError("expected even pitch 4..32, 2..128 entrances and 1..128 links")
    points = {}
    for name, ref in terms.items():
        ident(name)
        if isinstance(ref, dict):
            base = placed[ref["target"]]
            local = doc["assets"][base["asset"]]["anchors"][ref["anchor"]]
            p = add(base["at"], rotate(local, base["turns"]))
        else:
            p = coord(ref)
        points[name] = p
    x0, y0, z = next(iter(points.values()))
    sx, sy, sz = doc["size"]
    clear = req.get("clearance", 4)
    if type(clear) != int or not 1 <= clear <= 64 or not 0 <= z <= sz - clear:
        raise ValueError("invalid street level or clearance")
    for key, (x, y, h) in points.items():
        if (x - x0) % n or (y - y0) % n or h != z:
            raise ValueError("entrance off network grid: " + key)
    if len(set(points.values())) != len(points):
        raise ValueError("duplicate entrance position")
    water = set(req.get("water", []))
    if not water <= doc["assets"].keys():
        raise ValueError("unknown water asset")
    colors = req["colors"]
    for key in ("main", "branch", "border", "junction", "deck", "post"):
        if type(colors[key]) != int or not 1 <= colors[key] <= len(doc["palette"]):
            raise ValueError("invalid network color " + key)
    grid = {}
    sea = {}
    cache = {}
    total = 0
    for node in placed.values():
        if "asset" not in node:
            continue
        k = node["asset"]
        total += len(models[k]["xyz"]) // 4
        if total > 32000000:
            raise ValueError("world exceeds voxel budget")
        x, y, h = node["at"]
        if not 0 <= h < sz:
            raise ValueError("invalid base height")
        for (u, v), b in columns(models, cache, k, node["turns"]).items():
            pos = x + u, y + v
            grid[pos] = grid.get(pos, 0) | (b << h)
            if k in water:
                sea[pos] = h + b.bit_length()

    # None means blocked, zero is dry, positive is the required pier height.
    @lru_cache(maxsize=100000)
    def terrain(p):
        x, y = p
        if x < n // 2 or y < n // 2 or x + n // 2 > sx or y + n // 2 > sy:
            return None
        depth = None
        for i in range(x - n // 2, x + n // 2):
            for j in range(y - n // 2, y + n // 2):
                bits = grid.get((i, j), 0)
                if (bits >> z) & ((1 << clear) - 1):
                    return None
                top = (bits & ((1 << z) - 1)).bit_length()
                d = z - top
                if d and (top != sea.get((i, j)) or d > 255):
                    return None
                if depth is not None and depth != d:
                    return None
                depth = d
        return depth

    for name, p in points.items():
        if terrain(p[:2]) != 0:
            raise ValueError(f"blocked or unsupported entrance {name} at {p}")
    graph = defaultdict(set)
    trunk = set()
    paths = []
    serial = count()
    expanded = 0

    def find(start, targets, branch):
        nonlocal expanded
        if start in targets:
            return [start]
        target = next(iter(targets))
        queue = [(0, 0, next(serial), start, -1)]
        best = {(start, -1): 0}
        prev = {}
        while queue:
            _, cost, _, p, heading = heapq.heappop(queue)
            state = p, heading
            if best[state] != cost:
                continue
            expanded += 1
            if expanded > 250000:
                raise ValueError("network search budget exceeded")
            if p in targets and not terrain(p):
                path = [p]
                while state in prev:
                    state = prev[state]
                    path.append(state[0])
                return path[::-1]
            depth = terrain(p)
            for f, (dx, dy) in enumerate(DIRECTIONS):
                if depth and f != heading:
                    continue
                q = p[0] + dx * n, p[1] + dy * n
                d = terrain(q)
                if d is None:
                    continue
                if d and q in graph and p not in graph[q]:
                    continue
                g = (
                    cost
                    + (15 if d else 10)
                    + (4 if heading >= 0 and heading != f else 0)
                )
                if best.get((q, f), float("inf")) <= g:
                    continue
                best[q, f] = g
                prev[q, f] = state
                estimate = (
                    0
                    if branch
                    else 10 * ((abs(q[0] - target[0]) + abs(q[1] - target[1])) // n)
                )
                heapq.heappush(queue, (g + estimate, g, next(serial), q, f))
        raise ValueError(f"no network path from {start}")

    def join(path, main):
        for a, b in zip(path, path[1:]):
            graph[a].add(b)
            graph[b].add(a)
        if main:
            trunk.update(path)
        paths.append(dict(style="main" if main else "branch", centers=path))

    for pair in links:
        if not isinstance(pair, list) or len(pair) != 2 or pair[0] == pair[1]:
            raise ValueError("expected two distinct entrance names")
        a, b = (points[k][:2] for k in pair)
        join(find(a, {b}, False), True)

    def reachable():
        seen = set()
        stack = [min(graph)]
        while stack:
            p = stack.pop()
            if p not in seen:
                seen.add(p)
                stack.extend(graph[p] - seen)
        return seen

    # Connect disconnected arterial components before feeding smaller entrances.
    while len(seen := reachable()) < len(graph):
        dry = {p for p in seen if not terrain(p)}
        start = min(p for p in graph if p not in seen and not terrain(p))
        join(find(start, dry, True), True)
    for name, p in sorted(points.items()):
        if p[:2] not in graph:
            join(find(p[:2], graph, True), False)
    seen = reachable()
    if len(seen) != len(graph) or not all(p[:2] in seen for p in points.values()):
        raise ValueError("unreachable entrance")
    nodes = dict(doc["nodes"])
    assets = dict(doc["assets"])
    generated = {}
    counts = Counter()
    tiles = []
    spans = 0
    owners = {}
    segments = 0
    for i, (p, adj) in enumerate(sorted(graph.items())):
        mask = sum(
            1 << f
            for f, (dx, dy) in enumerate(DIRECTIONS)
            if (p[0] + n * dx, p[1] + n * dy) in adj
        )
        depth = terrain(p)
        style = "bridge" if depth else "main" if p in trunk else "branch"
        if depth:
            if mask not in (5, 10):
                raise ValueError("bridge must run straight between banks")
            spans += sum(q < p and not terrain(q) for q in adj)
        shape = {
            1: "end",
            2: "straight" if mask in (5, 10) else "corner",
            3: "tee",
            4: "cross",
        }[len(adj)]
        counts[style] += 1
        counts[shape] += 1
        if p in owners:
            tiles.append(
                dict(key=owners[p], center=p, mask=mask, style=style, shape=shape)
            )
            continue
        label = ident(f"{prefix}_{i}")
        length = 1
        if depth:
            segments += 1
            dx, dy = (n, 0) if mask == 5 else (0, n)
            while length < 4:
                q = p[0] + length * dx, p[1] + length * dy
                if (
                    q not in graph
                    or (q[0] - dx, q[1] - dy) not in graph[q]
                    or terrain(q) != depth
                ):
                    break
                owners[q] = label
                length += 1
        key = ident(f"{prefix}_{style}_{mask}_{depth}_{length}")
        if key not in generated:
            if key in assets:
                raise ValueError("network asset name collision")
            assets[key] = generated[key] = tile(
                n, mask, style, depth, colors, length, clear
            )
        if label in placed:
            raise ValueError("network instance name collision")
        nodes[label] = dict(asset=key, at=[p[0] - n // 2, p[1] - n // 2, z - depth])
        tiles.append(dict(key=label, center=p, mask=mask, style=style, shape=shape))
    return (
        dict(doc, assets=assets, nodes=nodes),
        dict(
            entrances=points,
            reachable=len(points),
            counts=counts,
            bridgeSpans=spans,
            bridgeSegments=segments,
            pitch=n,
            expanded=expanded,
            paths=paths,
            tiles=tiles,
        ),
        sorted(generated),
    )


def verify(report, placed, models, columns):
    """Traverse the road surface reconstructed from compiled instances."""
    cache = {}
    surface = set()
    z = next(iter(report["entrances"].values()))[2]
    for key in {t["key"] for t in report["tiles"]}:
        node = placed[key]
        x, y, h = node["at"]
        for (i, j), bits in columns(
            models, cache, node["asset"], node["turns"]
        ).items():
            if bits >> (z - h) == 1:
                surface.add((x + i, y + j))
    required = set()
    for t in report["tiles"]:
        x, y = t["center"]
        required.add((x, y))
        for face, (dx, dy) in enumerate(DIRECTIONS):
            if t["mask"] & (1 << face):
                for step in range(1, report["pitch"] // 2 + 1):
                    required.add((x + step * dx, y + step * dy))
    start = next(iter(report["entrances"].values()))[:2]
    todo = [start]
    seen = set()
    while todo:
        x, y = todo.pop()
        if (x, y) not in surface or (x, y) in seen:
            continue
        seen.add((x, y))
        todo.extend((x + dx, y + dy) for dx, dy in DIRECTIONS)
    if not required <= seen or any(
        p[:2] not in seen for p in report["entrances"].values()
    ):
        raise ValueError("compiled street surface is disconnected")
    report["verifiedSurfaceCells"] = len(seen)
