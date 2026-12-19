"""Local Jolt rigid batches and grid baking for Atlas."""

import argparse
import itertools
import json
import math
from pathlib import Path
import struct
import subprocess
import atlas
from placement import stability
from atlas import require
import world
from world_formats import parse_vox


def binary(cli):
    return cli.with_name("voxelier_rigid" + cli.suffix)


def model(sc, key):
    folder = sc.folder / "assets"
    require(folder.resolve() == folder, "invalid asset folder")
    data = atlas.readfile(folder / (world.ident(key) + ".vox"))
    require(atlas.sha(data) == sc.models[key][".vox"], "modified asset")
    return parse_vox(data)


def boxes(grid):
    # Merge matching runs of solid voxels along Z, X and Y.
    runs = set()
    for (x, y), bits in grid.items():
        while bits:
            z = (bits & -bits).bit_length() - 1
            n = ((bits >> z) ^ ((bits >> z) + 1)).bit_length() - 1
            bits -= ((1 << n) - 1) << z
            runs.add((x, y, z, x + 1, y + 1, z + n))
    for axis in (0, 1):
        merged = []
        for box in sorted(
            runs,
            key=lambda b: tuple(b[i] for i in range(6) if i not in (axis, axis + 3))
            + (b[axis],),
        ):
            if merged:
                prev = merged[-1]
                if prev[axis + 3] == box[axis] and all(
                    prev[i] == box[i] for i in range(6) if i not in (axis, axis + 3)
                ):
                    prev[axis + 3] = box[axis + 3]
                    continue
            merged.append(list(box))
        runs = merged
    return [
        [
            [(a + b) / 2 for a, b in zip(row, row[3:])],
            [b - a for a, b in zip(row, row[3:])],
        ]
        for row in runs
    ]


def ordinary(cli, static, bodies):
    proc = subprocess.run(
        [binary(cli)],
        input=atlas.pack(dict(terrain=static, bodies=bodies)),
        capture_output=True,
        timeout=60,
    )
    if proc.returncode and b"did not sleep" in proc.stderr:
        raise Unsettled("bodies still moving")
    require(
        proc.returncode == 0,
        proc.stderr.decode(errors="replace")[-500:] or "Jolt failed",
    )
    return json.loads(proc.stdout)


def interact(cli, payload, respond):
    """One Jolt process per run. Exchange failure decisions between fixed steps."""
    import threading
    import tempfile

    with tempfile.TemporaryFile() as errors, subprocess.Popen(
        [binary(cli)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors
    ) as process:
        timer = threading.Timer(60, process.kill)
        timer.start()
        try:
            message = payload
            while True:
                process.stdin.write(atlas.pack(message) + b"\n")
                process.stdin.flush()
                line = process.stdout.readline()
                if not line:
                    errors.seek(0)
                    reason = errors.read().decode(errors="replace")[-500:]
                    if "did not sleep" in reason:
                        raise Unsettled("bodies still moving")
                    raise ValueError(reason or "Jolt feedback timed out")
                packet = json.loads(line)
                if "hits" not in packet:
                    require(
                        process.wait() == 0 and packet.get("feedback"),
                        "Jolt feedback unavailable, rebuild voxelier_rigid",
                    )
                    return packet
                message = respond(packet)
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()


def terrain(sc, region, removed=(), clearance=None):
    l, b, r, t = region
    tiles = json.loads(atlas.readfile(sc.folder / "atlas.json"))["regions"]
    index = {}
    for x in range(l // 128, (r - 1) // 128 + 1):
        for y in range(b // 128, (t - 1) // 128 + 1):
            key = f"{x}_{y}"
            if key not in tiles:
                continue
            folder = sc.folder / "regions" / key
            require(folder.resolve() == folder, "invalid region")
            data = atlas.readfile(folder / "spatial.json")
            require(
                atlas.sha(data) == tiles[key]["indexHash"], "modified spatial index"
            )
            index.update(json.loads(data))
    cache = {}
    grid = {}
    fluids = {}
    for name, entry in sorted(index.items()):
        if name in removed:
            continue
        x, y, _, u, v, _ = entry["bounds"]
        if x >= r or y >= t or u <= l or v <= b:
            continue
        obj = sc.nodes[name]
        k, turn = obj["asset"], obj["turns"]
        if (k, turn) not in cache:
            world.columns({k: model(sc, k)}, cache, k, turn)
        ox, oy, oz = obj["at"]
        dest = fluids if entry["kind"] in ("cloud", "water") else grid
        for (i, j), bits in cache[k, turn].items():
            xy = (ox + i, oy + j)
            if l <= xy[0] < r and b <= xy[1] < t:
                dest[xy] = dest.get(xy, 0) | (bits << oz)
                if (
                    clearance is not None
                    and entry["kind"] == "road"
                    and any(v % 128 in (0, 127) for v in xy)
                ):
                    # Protect the four cells over every exposed boundary tread.
                    exposed = bits & ~(bits >> 1)
                    mask = 0
                    for dz in range(1, 5):
                        mask |= exposed << (oz + dz)
                    clearance[xy] = clearance.get(xy, 0) | mask
    return grid, fluids


def hull(m):
    size = m["size"]
    require(max(size) <= 24, "rigid prefab exceeds 24 voxels per axis")
    cols = world.columns({"m": m}, {}, "m", 0)
    points = set()
    for (x, y), mask in cols.items():
        for p in itertools.product(
            (x, x + 1), (y, y + 1), ((mask & -mask).bit_length() - 1, mask.bit_length())
        ):
            points.add(tuple(a - b / 2 for a, b in zip(p, size)))
    return sorted(points)


def raster(m, pose):
    # Sample the original colored cells in the inverse final orientation.
    cx, cy, cz, x, y, z, w = pose
    axes = (
        (1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)),
        (2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)),
        (2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)),
    )
    src = {(i, j, k): c for i, j, k, c in struct.iter_unpack("4B", m["xyz"])}
    size = m["size"]
    ext = [sum(abs(axis[i]) * s / 2 for axis, s in zip(axes, size)) for i in range(3)]
    ranges = [range(math.floor(v - d), math.ceil(v + d)) for v, d in zip(pose, ext)]
    cells = {}
    for i, j, k in itertools.product(*ranges):
        u, v, h = i + 0.5 - cx, j + 0.5 - cy, k + 0.5 - cz
        key = tuple(
            math.floor(a * u + b * v + c * h + s / 2)
            for (a, b, c), s in zip(axes, size)
        )
        if key in src:
            cells[i, j, k] = src[key]
    require(cells, "empty raster after rotation")
    origin = list(map(min, zip(*cells)))
    dims = [max(line) - a + 1 for line, a in zip(zip(*cells), origin)]
    palette = {}
    recipe = []
    cols = {}
    for (i, j, k), c in sorted(cells.items()):
        a, b, h = i - origin[0], j - origin[1], k - origin[2]
        rgb = m["palette"][4 * c - 4 : 4 * c - 1].hex()
        color = palette.setdefault(rgb, len(palette) + 1)
        recipe.append([a, b, h, a, b, h, color])
        cols[a, b] = cols.get((a, b), 0) | (1 << h)
    return origin, cols, dict(size=dims, palette=list(palette), boxes=recipe)


def fit(origin, cols, occupied, blocked, region, height):
    # Do not silently move a body far away from its simulated rest pose.
    l, b, r, t = region
    x, y, z = origin
    mass = sum(bits.bit_count() for bits in cols.values())
    center = [
        sum((xy[i] + 0.5) * bits.bit_count() for xy, bits in cols.items()) / mass
        for i in range(2)
    ]
    shifts = sorted(
        itertools.product(range(-2, 3), repeat=3), key=lambda d: sum(v * v for v in d)
    )
    for dx, dy, dz in shifts:
        if dx * dx + dy * dy + dz * dz > 6 or z + dz < 0:
            continue
        masks = {}
        contacts = set()
        for (u, v), bits in cols.items():
            xy = (x + dx + u, y + dy + v)
            mask = bits << (z + dz)
            if not (l <= xy[0] < r and b <= xy[1] < t and mask.bit_length() <= height):
                break
            solid = occupied.get(xy, 0)
            if mask & (solid | blocked.get(xy, 0)):
                break
            if mask & 1 or (mask >> 1) & solid:
                contacts.add((u, v))
            masks[xy] = mask
        else:
            if contacts and (margin := stability(contacts, center)) > 1e-7:
                return (
                    [x + dx, y + dy, z + dz],
                    [dx, dy, dz],
                    len(contacts),
                    margin,
                    masks,
                )
    return None


class Unsettled(ValueError):
    """A different release seed may yield a bakeable configuration."""


def simulate(sc, cli, batch):
    attempts = batch.get("attempts", 1)
    require(
        type(attempts) == int
        and 1 <= attempts <= 8
        and ("effects" in batch or "structure" in batch or attempts == 1),
        "expected 1..8 effect attempts",
    )
    failures = []
    for i in range(attempts):
        try:
            candidate = batch if not i else dict(batch, seed=batch.get("seed", 0) + i)
            report, patch, frames = solve(sc, cli, candidate)
            if "effects" in batch or "structure" in batch:
                report["retries"] = failures
            return report, patch, frames
        except Unsettled as exc:
            failures.append(str(exc))
    raise ValueError("No stable layout: " + "; ".join(failures))


def solve(sc, cli, batch):
    region = atlas.region(batch["area"])
    l, b, r, t = region
    require(
        r - l <= 128 and t - b <= 128 and r <= sc.size[0] and t <= sc.size[1],
        "expected local area up to 128 x 128",
    )
    models = {}
    removed = []
    if "structure" in batch:
        import structure

        require(
            "effects" not in batch and "bodies" not in batch, "choose one batch type"
        )
        context = {}
        specs, models, removed, graph = structure.expand(
            sc, batch, model, terrain, context
        )
    elif "effects" in batch:
        from effects import expand

        require("bodies" not in batch, "choose bodies or effects")
        specs, models, removed = expand(sc, batch, model)
    else:
        specs = batch["bodies"]
    require(isinstance(specs, list) and 1 <= len(specs) <= 64, "expected 1..64 bodies")
    prefix = world.ident(batch["library"])
    clearance = {} if ("effects" in batch or "structure" in batch) else None
    feedback = any(s.get("held") for s in specs) and "structure" in batch
    grid, blocked = terrain(sc, region, graph if feedback else removed, clearance)
    static = boxes(grid)
    static.append([[(l + r) / 2, (b + t) / 2, -0.5], [r - l, t - b, 1]])
    bodies = []
    names = set()
    bounds = []
    for item in specs:
        name = world.ident(item["id"])
        require(name not in names and name not in sc.nodes, "duplicate body id")
        names.add(name)
        asset = world.ident(item["asset"])
        require(asset in sc.models or asset in models, "unknown asset " + asset)
        if asset not in models:
            models[asset] = model(sc, asset)
        m = models[asset]
        at = item["at"]
        require(
            isinstance(at, list) and len(at) == 3 and all(type(x) == int for x in at),
            "integer release XYZ required",
        )
        end = [v + s for v, s in zip(at, m["size"])]
        require(
            l <= at[0]
            and end[0] <= r
            and b <= at[1]
            and end[1] <= t
            and 0 <= at[2]
            and end[2] <= sc.size[2],
            "release outside area",
        )
        require(
            all(
                any(h <= p or a >= q for a, h, p, q in zip(at, end, lo, hi))
                for lo, hi in bounds
            ),
            "overlapping release boxes",
        )
        bounds.append((at, end))
        for xy in itertools.product(range(at[0], end[0]), range(at[1], end[1])):
            require(
                not (grid.get(xy, 0) | blocked.get(xy, 0))
                & ((1 << end[2]) - (1 << at[2])),
                "release intersects world",
            )
        bodies.append(
            dict(
                center=[(a + h) / 2 for a, h in zip(at, end)],
                points=hull(m),
                releaseTick=item.get("releaseTick", 0) if "structure" in batch else 0,
                velocity=item.get("velocity", [0] * 3),
                spin=item.get("spin", [0] * 3),
                mass=item.get("mass", 10),
                friction=item.get("friction", 0.6),
                bounce=item.get("bounce", 0.12),
            )
        )
    if feedback:
        for body, spec in zip(bodies, specs):
            body.update(
                held=spec["held"],
                impactLimit=graph[spec["effect"]].get("impactLimit", 0),
            )
        run = interact(
            cli,
            dict(terrain=static, bodies=bodies, feedback=True),
            lambda packet: structure.respond(
                packet,
                specs,
                graph,
                context["evaluate"],
                batch["structure"].get("delay", 18),
            ),
        )
        removed = sorted(
            (n for n, m in graph.items() if m["wave"] is not None),
            key=lambda n: graph[n]["tick"],
        )
        for item, peak in zip(specs, run.pop("peakImpulses")):
            state = graph[item["effect"]]
            if item["held"] and "impactLimit" in state:
                state["peakImpulse"] = max(peak, state.get("peakImpulse", 0))
        timeline = sorted({graph[n]["tick"] for n in removed})
        for name in removed:
            graph[name]["wave"] = timeline.index(graph[name]["tick"])
        grid, blocked = terrain(sc, region, removed, clearance)
        keep = [i for i, s in enumerate(specs) if s["effect"] in removed]
        specs = [specs[i] for i in keep]
        for key in ("rotation", "horizontalTravel", "pathBounds"):
            run[key] = [run[key][i] for i in keep]
        for frame in run["frames"]:
            frame["poses"] = [frame["poses"][i] for i in keep]
    else:
        run = ordinary(cli, static, bodies)
    run.pop("peakImpulses", None)
    frames = run.pop("frames")
    poses = frames[-1]["poses"]
    for xy, mask in (clearance or {}).items():
        blocked[xy] = blocked.get(xy, 0) | mask
    ready = []
    for i, item in enumerate(specs):
        m = models[item["asset"]]
        radius = math.hypot(*m["size"]) / 2
        x, y, z, ex, ey, ez = run["pathBounds"][i]
        if not (
            l + radius <= x
            and ex <= r - radius
            and b + radius <= y
            and ey <= t - radius
            and z >= -0.1
            and ez <= sc.size[2]
        ):
            raise Unsettled("trajectory leaves local terrain, enlarge area")
        origin, cols, recipe = raster(m, poses[i])
        ready.append((origin[2], i, origin, cols, recipe))
    assets = {}
    put = {}
    results = []
    for _, i, origin, cols, recipe in sorted(ready):
        item = specs[i]
        name = item["id"]
        # Small sub-cell sampling shifts can recover a lost supporting face
        # after rounding a resting convex body to the integer lattice.
        options = []
        pose = poses[i]
        for phase in [
            (0, 0, 0),
            (0.25, 0, 0),
            (-0.25, 0, 0),
            (0, 0.25, 0),
            (0, -0.25, 0),
            (0, 0, 0.25),
            (0, 0, -0.25),
        ]:
            if any(phase):
                origin, cols, recipe = raster(
                    models[item["asset"]],
                    [pose[k] + phase[k] for k in range(3)] + pose[3:],
                )
            solution = fit(origin, cols, grid, blocked, region, sc.size[2])
            if solution:
                at, delta, contacts, margin, masks = solution
                error = math.dist([a + b for a, b in zip(delta, phase)], [0] * 3)
                options.append((error, solution, phase, recipe))
                if not error:
                    break
        if not options:
            raise Unsettled("no stable bake within grid tolerance for " + name)
        _, (at, delta, contacts, margin, masks), phase, recipe = min(
            options, key=lambda x: x[0]
        )
        for xy, mask in masks.items():
            grid[xy] = grid.get(xy, 0) | mask
        assets[name] = recipe
        put[name] = dict(asset=world.ident(prefix + "_" + name), at=at, turns=0)
        results.append(
            dict(
                id=name,
                asset=item["asset"],
                at=at,
                pose=poses[i],
                adjustment=delta,
                phase=phase,
                margin=margin,
                contacts=contacts,
                rotation=run["rotation"][i],
                travel=run["horizontalTravel"][i],
            )
        )
    run.update(
        order=[item["id"] for item in specs],
        id=results[0]["id"],
        at=results[0]["at"],
        bodies=results,
        staticBoxes=len(static),
        seconds=run["ticks"] / run["hz"],
    )
    if "effects" in batch:
        from effects import summary

        try:
            run["effects"] = summary(batch, specs, models, put, assets, results)
        except ValueError as exc:
            raise Unsettled(str(exc)) from exc
        run["seed"] = batch.get("seed", 0)
        run["removed"] = removed
    if "structure" in batch:
        run.update(
            seed=batch.get("seed", 0),
            removed=removed,
            structure=graph,
            hit=batch["structure"]["hit"],
            effects=[
                dict(
                    id=name,
                    kind=name,
                    members=[s["id"] for s in specs if s["effect"] == name],
                )
                for name in removed
            ],
        )
    patch = dict(area=batch["area"], libraries={prefix: assets}, put=put)
    if removed:
        patch["remove"] = removed
    return run, patch, frames


if __name__ == "__main__":
    from editor import Scene

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("source")
    parser.add_argument("batch", type=Path)
    parser.add_argument("--voxelier", type=Path, required=True)
    parser.add_argument("--output")
    parser.add_argument("--trace", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    batch = json.loads(args.batch.read_bytes())
    report, patch, frames = simulate(
        Scene(root, args.source),
        args.voxelier.resolve(),
        batch,
    )
    if args.trace:
        with args.trace.open("xb") as file:
            file.write(atlas.pack(dict(batch=batch, report=report, frames=frames)))
    if args.output:
        result = world.revisions.publish(
            root,
            args.voxelier.resolve(),
            args.source,
            args.output,
            dict(action="edit", patch=patch, author="Jolt"),
        )
        require(result["published"], str(result)[:300])
        report["output"] = args.output
    print(json.dumps(report))
