"""Member-scale bearing graph for voxel structures. Coordinates are world cells."""

from collections import defaultdict
import math
import random
import struct

from atlas import require, region
from effects import split
from placement import stability
from world import ident


def analyze(parts, foundation, hit, radius, context=None):
    """Return the original support graph and synchronous failure waves."""
    owners = {}
    centers = {}
    for name, p in parts.items():
        for xyz in p["cells"]:
            require(xyz not in owners, "overlapping structural members")
            owners[xyz] = name
        centers[name] = tuple(
            sum(x[j] + 0.5 for x in p["cells"]) / len(p["cells"]) for j in (0, 1)
        )
    edges = {}
    for name, p in parts.items():
        contacts = defaultdict(set)
        for x, y, z in p["cells"]:
            below = owners.get((x, y, z - 1))
            if below == name:
                continue
            if below or z == 0 or (foundation.get((x, y), 0) >> (z - 1)) & 1:
                contacts[below].add((x, y))
        edges[name] = contacts
    # Resolve loads from dependents into lower supports. Reject cycles rather
    # than treating interlocked unsupported pieces as a foundation.
    order = []
    pending = set(parts)
    while pending:
        ready = sorted(n for n in pending if pending.isdisjoint(edges[n]))
        require(ready, "cyclic bearing contacts: split interlocking members")
        order.extend(ready)
        pending.difference_update(ready)

    def evaluate(broken):
        forces = {
            n: [p["weight"], *(v * p["weight"] for v in centers[n])]
            for n, p in parts.items()
        }
        failures = {}
        loads = {}
        for name in reversed(order):
            if name in broken:
                continue
            weight, mx, my = forces[name]
            loads[name] = weight
            supports = {k: v for k, v in edges[name].items() if k not in broken}
            footprint = set().union(*supports.values())
            if not supports:
                failures[name] = "unsupported"
            elif stability(footprint, [mx / weight, my / weight]) <= 1e-7:
                failures[name] = "tipping"
            elif weight > parts[name]["capacity"]:
                failures[name] = "overload"
            total = sum(map(len, supports.values()))
            for lower, points in supports.items():
                if lower is None:
                    continue
                # Share the reaction by bearing area, applied at each patch centroid.
                forces[lower][0] += weight * len(points) / total
                for j in (0, 1):
                    forces[lower][j + 1] += (
                        weight * sum(p[j] + 0.5 for p in points) / total
                    )
        return failures, loads

    if context is not None:
        context["evaluate"] = evaluate
    invalid, baseline = evaluate({})
    require(not invalid, "unstable before impact: " + str(invalid))
    struck = {n for pos, n in owners.items() if math.dist(pos, hit) <= radius}
    require(struck, "impact misses all structural voxels")
    failed = {}
    causes = {n: "impact" for n in struck}
    loads = baseline
    wave = 0
    while causes:
        for name in sorted(causes):
            failed[name] = dict(
                wave=wave,
                reason=causes[name],
                load=loads[name],
                lost=sorted(
                    k for k in edges[name] if k in failed and failed[k]["wave"] < wave
                ),
            )
        causes, loads = evaluate(failed)
        wave += 1
    return {
        n: dict(
            role=p["role"],
            weight=p["weight"],
            capacity=p["capacity"],
            baseline=baseline[n],
            supports={k: len(v) for k, v in edges[n].items() if k is not None},
            ground=len(edges[n].get(None, ())),
            **failed.get(n, dict(reason="retained", load=loads.get(n), wave=None))
        )
        for n, p in parts.items()
    }


def expand(scene, batch, load, terrain, context=None):
    rule = batch["structure"]
    members = rule["members"]
    require(
        isinstance(members, dict) and 1 <= len(members) <= 64, "expected 1..64 members"
    )
    require(
        rule.keys() <= {"members", "hit", "radius", "delay", "strength", "direction"},
        "unknown structure option",
    )
    hit = rule["hit"]
    radius = rule.get("radius", 0)
    delay = rule.get("delay", 18)
    force = rule.get("strength", 1)
    require(
        isinstance(hit, list) and len(hit) == 3 and all(type(x) == int for x in hit),
        "expected world XYZ hit",
    )
    require(
        type(radius) in (int, float)
        and 0 <= radius <= 32
        and type(delay) == int
        and 1 <= delay <= 120
        and type(force) in (int, float)
        and 0 < force <= 2,
        "invalid damage parameters",
    )
    direction = rule.get("direction", [0, -1])
    require(
        isinstance(direction, list)
        and len(direction) == 2
        and all(type(v) in (float, int) and abs(v) <= 1e6 for v in direction)
        and math.hypot(*direction) > 1e-8,
        "invalid horizontal direction",
    )
    dx, dy = [v / math.hypot(*direction) for v in direction]
    l, b, r, t = area = region(batch["area"])
    parts = {}
    for name, spec in sorted(members.items()):
        require(ident(name) in scene.nodes, "missing member " + name)
        node = scene.nodes[name]
        require("parent" not in node and "snap" not in node, "use standalone members")
        require(
            spec.keys() <= {"role", "weight", "capacity", "impactLimit"}
            and spec["role"] in ("column", "beam", "wall", "roof"),
            "invalid member specification",
        )
        if "impactLimit" in spec:
            limit = spec["impactLimit"]
            require(
                type(limit) in (int, float) and 1e-6 <= limit <= 1e9,
                "invalid impactLimit",
            )
        m = load(scene, node["asset"])
        require(max(m["size"]) <= 24, "split members longer than 24 voxels")
        x, y, z = node["at"]
        cells = set()
        for i, j, k, _ in struct.iter_unpack("4B", m["xyz"]):
            u, v = ((i, j), (-1 - j, i), (-1 - i, -1 - j), (j, -1 - i))[node["turns"]]
            require(l <= x + u < r and b <= y + v < t, "member outside simulation area")
            cells.add((x + u, y + v, z + k))
        weight = spec.get("weight", len(cells))
        capacity = spec.get("capacity", 1000000000)
        require(
            all(type(v) in (int, float) and 0 < v <= 1e9 for v in (weight, capacity)),
            "invalid weight or capacity",
        )
        parts[name] = dict(
            cells=cells, role=spec["role"], weight=weight, capacity=capacity, model=m
        )
    foundation, _ = terrain(scene, area, members)
    graph = analyze(parts, foundation, hit, radius, context)
    feedback = any("impactLimit" in spec for spec in members.values())
    bodies, models, removed = [], {}, []
    for name, state in graph.items():
        held = state["wave"] is None
        if held and not feedback:
            continue
        if not held:
            removed.append(name)
        node = scene.nodes[name]
        rng = random.Random(str(batch.get("seed", 0)) + ":" + name)
        crushed = state["reason"] in ("impact", "overload")
        step = (
            5
            if crushed
            else (
                3
                if held and "impactLimit" in members[name]
                else 8 if state["role"] == "roof" else 24
            )
        )
        if not held:
            state["tick"] = state["wave"] * delay
            require(state["tick"] <= 1200, "decrease release delay")
        if "impactLimit" in members[name]:
            state["impactLimit"] = members[name]["impactLimit"]
        source = parts[name]["model"]
        if crushed:
            # Sever the directly hit cells. Buckling crushes one course at the foot.
            data = bytearray()
            for a, b, c, color in struct.iter_unpack("4B", source["xyz"]):
                u, v = ((a, b), (-1 - b, a), (-1 - a, -1 - b), (b, -1 - a))[
                    node["turns"]
                ]
                px, py, pz = node["at"]
                if state["reason"] == "impact":
                    if math.dist((px + u, py + v, pz + c), hit) <= radius:
                        continue
                elif c == 0:
                    continue
                data.extend((a, b, c, color))
            state["crushedVoxels"] = (len(source["xyz"]) - len(data)) // 4
            require(data, "impact consumes whole member, reduce radius")
            source = dict(source, xyz=bytes(data))
        for i, (off, m) in enumerate(split(source, step, node["turns"])):
            key = ident("Break_" + name + "_" + str(i))
            require(key not in scene.models, "generated asset name already exists")
            models[key] = m
            at = [a + b for a, b in zip(node["at"], off)]
            speed = force * (22 if state["reason"] == "impact" else 15)
            velocity = [0, 0, 0]
            if crushed:
                side = rng.uniform(-7, 7) * force
                forward = speed * rng.uniform(0.8, 1.2)
                velocity = [
                    dx * forward - dy * side,
                    dy * forward + dx * side,
                    rng.uniform(0, 2) * force,
                ]
            spin = [rng.uniform(-2, 2) for _ in range(3)] if crushed else [0, 0, 0]
            bodies.append(
                dict(
                    id=ident(name + "_part" + str(i)),
                    asset=key,
                    at=at,
                    releaseTick=state.get("tick", 0),
                    held=held,
                    velocity=velocity,
                    spin=spin,
                    friction=0.55,
                    bounce=0.04,
                    mass=max(
                        0.1,
                        state["weight"]
                        * len(m["xyz"])
                        / len(parts[name]["model"]["xyz"])
                        / 10,
                    ),
                    effect=name,
                )
            )
    require(
        len(bodies) <= 64, "more than 64 simulation fragments including held members"
    )
    return bodies, models, removed, graph


def respond(packet, specs, graph, evaluate, delay):
    """Retire struck members, then redistribute loads across surviving contacts."""
    broken = {k for k, v in graph.items() if v["wave"] is not None}
    hits = {}
    for event in packet["hits"]:
        name = specs[event["target"]]["effect"]
        if name not in broken and event["impulse"] > hits.get(name, {}).get(
            "impulse", 0
        ):
            hits[name] = event
    causes = dict.fromkeys(hits, "collision")
    plan = []
    tick = packet["tick"]
    wave = 1 + max(graph[n]["wave"] for n in broken)
    while causes:
        for name, reason in sorted(causes.items()):
            state = graph[name]
            state.update(
                reason=reason,
                tick=tick,
                wave=wave,
                lost=sorted(broken.intersection(state["supports"])),
            )
            event = hits.get(name)
            if event:
                state.update(
                    impulse=event["impulse"], striker=specs[event["source"]]["id"]
                )
            for i, item in enumerate(specs):
                if item["effect"] != name:
                    continue
                velocity = [0] * 3
                if event and i == event["target"]:
                    speed = min(90, event["impulse"] / (0.2 * item["mass"]))
                    velocity = [speed * v for v in event["normal"]]
                plan.append(dict(index=i, tick=tick, velocity=velocity))
        broken.update(causes)
        causes, loads = evaluate(broken)
        for name, load in loads.items():
            graph[name]["load"] = load
        wave += 1
        tick += delay
    return plan
