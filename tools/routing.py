"""A* on module centers with directed entry and exit ports."""

import heapq
from itertools import count


def solve(doc, placed, models, requests, columns, rotate, add, coord, ident):
    if not isinstance(requests, list) or not 1 <= len(requests) <= 32:
        raise ValueError("expected 1..32 routes")
    grid = {}
    cache = {}
    size = doc["size"]
    assets = doc["assets"]
    nodes = dict(doc["nodes"])
    reports = {}
    remaining = 32000000

    def cells(node):
        key, t = node["asset"], node["turns"]
        x, y, z = node["at"]
        for (u, v), bits in columns(models, cache, key, t).items():
            yield (x + u, y + v), bits

    def reserve(node):
        nonlocal remaining
        remaining -= len(models[node["asset"]]["xyz"]) // 4
        if remaining < 0:
            raise ValueError("world exceeds voxel budget")
        z = node["at"][2]
        for (x, y), bits in cells(node):
            if not (
                0 <= x < size[0]
                and 0 <= y < size[1]
                and 0 <= z <= size[2] - bits.bit_length()
            ):
                raise ValueError("existing instance outside world")
            mask = bits << z
            if grid.get((x, y), 0) & mask:
                raise ValueError("existing overlap")
            grid[x, y] = grid.get((x, y), 0) | mask

    for node in placed.values():
        if "asset" in node:
            reserve(node)

    for req in requests:
        name = ident(req["key"])
        if name in reports:
            raise ValueError("duplicate route " + name)
        start, end = coord(req["start"]), coord(req["end"])
        pitch = req["pitch"]
        if type(pitch) != int or not 2 <= pitch <= 256 or pitch % 2:
            raise ValueError("pitch must be even, 2..256")
        half = pitch // 2
        if start[2] != end[2] or any((a - b) % pitch for a, b in zip(start, end)):
            raise ValueError(name + ": endpoints must be on the same level and lattice")
        for p in (start, end):
            if not all(0 <= v < s for v, s in zip(p, size)):
                raise ValueError(name + ": endpoint outside world")
        for k in ("startFace", "endFace"):
            if k in req and (type(req[k]) != int or req[k] not in range(4)):
                raise ValueError("invalid travel direction")
        kind = ident(req["kind"])
        modules = req["modules"]
        if not isinstance(modules, list) or not 1 <= len(modules) <= 32:
            raise ValueError("expected 1..32 module choices")
        options = []
        seam = None
        for key in modules:
            asset = assets[ident(key)]
            if list(models[key]["size"][:2]) != [pitch, pitch]:
                raise ValueError(key + ": expected square module matching pitch")
            faces = []
            for port, role in (("entry", "in"), ("exit", "out")):
                socket = asset["ports"][port]
                if socket["kind"] != kind or socket.get("role", "both") not in (
                    role,
                    "both",
                ):
                    raise ValueError(key + ": incompatible " + port)
                face = socket["face"]
                faces.append(face)
                dx, dy, _ = rotate((half, 0, 0), face)
                u, v, h = asset["anchors"][port]
                if seam is None:
                    seam = h
                if (u, v, h) != (half + dx, half + dy, seam) or not 0 <= h < 256:
                    raise ValueError(key + ": misaligned port " + port)
                # Both central cells must touch the face at the shared seam height.
                cols = columns(models, cache, key, 0)
                for offset in (-1, 0):
                    i = u + (offset if not dx else -int(dx > 0))
                    j = v + (offset if not dy else -int(dy > 0))
                    if not cols.get((i, j), 0) & (1 << h):
                        raise ValueError(key + ": gap at " + port)
            if faces[0] == faces[1]:
                raise ValueError("entry and exit must differ")
            options.append((key, *faces))

        def heuristic(p):
            return (abs(p[0] - end[0]) + abs(p[1] - end[1])) // pitch

        rejected = {}

        def fits(node):
            z = node["at"][2]
            support = False
            for (x, y), bits in cells(node):
                if not (
                    0 <= x < size[0]
                    and 0 <= y < size[1]
                    and z + bits.bit_length() <= size[2]
                ):
                    return "outside"
                mask = bits << z
                other = grid.get((x, y), 0)
                if mask & other:
                    return "overlap"
                support |= bool(mask & 1 or (mask >> 1) & other)
            return None if support else "unsupported"

        # A state is an unfilled tile and the direction travelling into it.
        queue = []
        serial = count()
        best = {}
        previous = {}
        for direction in range(4):
            if direction == req.get("startFace", direction):
                state = start, direction
                best[state] = 0
                heapq.heappush(queue, (heuristic(start), 0, next(serial), state))
        expanded = 0
        solution = None
        while queue:
            _, cost, _, state = heapq.heappop(queue)
            if cost != best[state]:
                continue
            p, direction = state
            expanded += 1
            if expanded > 50000:
                raise ValueError(name + ": route search budget exceeded")
            for key, entry, exit_face in options:
                t = (direction + 2 - entry) % 4
                out = (exit_face + t) % 4
                bend = out != direction
                if p == start and "startFace" not in req and bend:
                    continue
                if p == end and out != req.get("endFace", direction):
                    continue
                origin = add(p, rotate((-half, -half, 0), t))
                node = dict(asset=key, turns=t, at=origin)
                problem = fits(node)
                if problem:
                    rejected[problem] = rejected.get(problem, 0) + 1
                    continue
                segment = (p, node, bend)
                if p == end:
                    solution = [segment]
                    while state in previous:
                        state, segment = previous[state]
                        solution.append(segment)
                    solution.reverse()
                    break
                q = add(p, rotate((pitch, 0, 0), out))
                if not (0 <= q[0] < size[0] and 0 <= q[1] < size[1]):
                    continue
                neighbor = q, out
                score = cost + 1 + int(bend)
                if score >= best.get(neighbor, float("inf")):
                    continue
                # A loop returning with a different heading still occupies the same tile.
                ancestor = state
                while ancestor in previous and ancestor[0] != q:
                    ancestor = previous[ancestor][0]
                if ancestor[0] == q:
                    continue
                best[neighbor] = score
                previous[neighbor] = state, segment
                heapq.heappush(
                    queue, (score + heuristic(q), score, next(serial), neighbor)
                )
            if solution:
                break
        if not solution:
            raise ValueError(
                f"{name}: no route after {expanded} states, rejected {rejected}"
            )
        if len(solution) > 120:
            raise ValueError(name + ": route exceeds 120 linked tiles")
        path = []
        for i, (point, node, bend) in enumerate(solution):
            label = ident(f"{name}_{i}")
            if label in placed or label in nodes:
                raise ValueError("duplicate route instance " + label)
            reserve(node)
            nodes[label] = (
                node
                if not i
                else dict(
                    asset=node["asset"],
                    snap={"target": path[-1]["key"], "from": "entry", "to": "exit"},
                )
            )
            path.append(dict(key=label, center=point, **node))
        reports[name] = dict(
            path=path,
            tiles=len(path),
            turns=sum(b for _, _, b in solution),
            expanded=expanded,
            rejected=rejected,
        )
    return dict(doc, nodes=nodes), reports
