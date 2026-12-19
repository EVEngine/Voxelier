"""Expand seeded scene effects into a single interacting Jolt batch."""

import math
import random
import struct
from collections import defaultdict

from atlas import require
from world import ident


def split(model, step, turns=0):
    """Partition occupied cells, retaining every source color and pivot offset."""
    groups = defaultdict(list)
    cuts = [math.ceil(s / step) for s in model["size"]]
    for x, y, z, c in struct.iter_unpack("4B", model["xyz"]):
        u, v = ((x, y), (-1 - y, x), (-1 - x, -1 - y), (y, -1 - x))[turns]
        groups[
            tuple(a * n // s for a, n, s in zip((x, y, z), cuts, model["size"]))
        ].append((u, v, z, c))
        require(len(groups) <= 64, "too many fragments, increase chunk size")
    for _, cells in sorted(groups.items()):
        low = list(map(min, zip(*cells)))[:3]
        size = [hi - lo + 1 for lo, hi in zip(low, map(max, zip(*cells)))]
        data = bytes(a - b for cell in cells for a, b in zip(cell, low + [0]))
        yield low, dict(model, size=size, xyz=data)


def expand(scene, batch, load):
    effects = batch["effects"]
    require(
        isinstance(effects, list) and 1 <= len(effects) <= 64, "expected 1..64 effects"
    )
    require(type(batch.get("seed", 0)) == int, "integer seed required")
    bodies = []
    generated = {}
    removed = []
    names = set()
    for effect in effects:
        require(len(bodies) < 64, "combined effects exceed 64 rigid bodies")
        kind = effect["kind"]
        require(
            effect.keys()
            <= (
                {"kind", "id", "strength", "asset", "at"}
                | ({"target", "chunk"} if kind == "collapse" else {"count"})
            ),
            "unknown effect option",
        )
        prefix = ident(effect["id"])
        require(prefix not in names, "duplicate effect id")
        names.add(prefix)
        require(kind in ("collapse", "rubble", "cargo", "logs"), "unknown effect")
        rng = random.Random(str(batch.get("seed", 0)) + ":" + prefix)
        force = effect.get("strength", 1.6 if kind == "collapse" else 1)
        require(type(force) in (int, float) and 0 < force <= 3, "invalid strength")
        target = effect.get("target")
        turns = 0
        if target is not None:
            ident(target)
            require(
                kind == "collapse" and "at" not in effect and "asset" not in effect,
                "target requires collapse without at or asset",
            )
            require(
                target in scene.nodes and target not in removed,
                "invalid collapse target",
            )
            node = scene.nodes[target]
            require(
                "parent" not in node and "snap" not in node,
                "collapse standalone instances only",
            )
            asset = node["asset"]
            at = node["at"]
            turns = node["turns"]
            removed.append(target)
        else:
            asset = ident(effect["asset"])
            at = effect["at"]
        require(
            isinstance(at, list) and len(at) == 3 and all(type(x) == int for x in at),
            "expected integer at",
        )
        require(asset in scene.models, "missing asset " + asset)
        model = load(scene, asset)
        x, y, z = at
        if kind == "collapse":
            step = effect.get("chunk", 12)
            require(type(step) == int and 3 <= step <= 24, "chunk must be 3..24")
            chunks = list(split(model, step, turns))
            require(len(chunks) > 1, "building fits in one chunk")
            cx, cy = [
                sum(off[j] + m["size"][j] / 2 for off, m in chunks) / len(chunks)
                for j in (0, 1)
            ]
            for i, (off, m) in enumerate(chunks):
                name = ident(f"{prefix}_{i}")
                key = ident("Shard_" + name)
                require(key not in scene.models, "reserved shard asset already exists")
                generated[key] = m
                # Break the supporting courses outward, leaving the upper courses to gravity.
                push = min(99.0, force * (43 if off[2] == 0 else 5))
                dx = off[0] + m["size"][0] / 2 - cx
                dy = off[1] + m["size"][1] / 2 - cy
                norm = max(1, math.hypot(dx, dy))
                velocity = [push * dx / norm, push * dy / norm, 0]
                pos = [a + b for a, b in zip(at, off)]
                bodies.append(
                    dict(
                        id=name,
                        asset=key,
                        at=pos,
                        velocity=velocity,
                        spin=[rng.uniform(-2, 2) * force for _ in range(3)],
                        mass=max(1, len(m["xyz"]) / 16),
                        friction=0.34,
                        bounce=0.06,
                        effect=prefix,
                    )
                )
        else:
            count = effect.get("count", 6)
            require(type(count) == int and 1 <= count <= 64, "count must be 1..64")
            sx, sy, sz = model["size"]
            for i in range(count):
                if kind == "cargo":
                    pos = [x + (i % 2) * (sx + 1), y, z + i // 2 * (sz + 1)]
                    velocity = [(-1) ** i * 1.4, 0, 0]
                    spin = [rng.uniform(-0.45, 0.45) for _ in range(3)]
                    mass, friction = 10, 0.75
                elif kind == "rubble":
                    pos = [x + (i % 2) * (sx + 1), y, z + i // 2 * (sz + 2)]
                    velocity = [rng.uniform(-3, 3), rng.uniform(-8, -4), -1]
                    spin = [rng.uniform(-3, 3) for _ in range(3)]
                    mass, friction = 24, 0.65
                else:
                    pos = [
                        x + rng.randint(-3, 3),
                        y + (i % 3) * (sy + 2),
                        z + i // 3 * (sz + 2),
                    ]
                    velocity = [rng.uniform(-5, 5), rng.uniform(-3, 3), 0]
                    spin = [rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-3, 3)]
                    mass, friction = 8, 0.8
                bodies.append(
                    dict(
                        id=ident(f"{prefix}_{i}"),
                        asset=asset,
                        at=pos,
                        velocity=[v * force for v in velocity],
                        spin=[v * force for v in spin],
                        mass=mass,
                        friction=friction,
                        bounce=0.08,
                        effect=prefix,
                    )
                )
    require(len(bodies) <= 64, "combined effects exceed 64 rigid bodies")
    return bodies, generated, removed


def summary(batch, specs, models, put, assets, results):
    index = {r["id"]: r for r in results}
    stats = []
    for effect in batch["effects"]:
        items = [s for s in specs if s["effect"] == effect["id"]]
        ids = [s["id"] for s in items]
        initial = max(s["at"][2] + models[s["asset"]]["size"][2] for s in items)
        final = max(put[n]["at"][2] + assets[n]["size"][2] for n in ids)
        if effect["kind"] == "collapse":
            height = initial - min(s["at"][2] for s in items)
            require(
                initial - final >= max(1, height * 0.15),
                "building remained standing: vary strength or chunk",
            )
        stats.append(
            dict(
                kind=effect["kind"],
                id=effect["id"],
                members=ids,
                initialTop=initial,
                finalTop=final,
                maxTravel=max(index[n]["travel"] for n in ids),
            )
        )
    return stats
