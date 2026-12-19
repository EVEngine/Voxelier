"""Sparse scene planner, independent prefab compiler and world assembly."""

import argparse
import atlas
import revisions
import stitch
import routing
import streets
import terrain
import nature
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

from world_formats import parse_vox, export_scene, overview

ID = r"[a-zA-Z][a-zA-Z0-9_-]{0,63}"
ORIGIN = (0, 0, 0)


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def ident(value):
    need(isinstance(value, str) and re.fullmatch(ID, value), "invalid identifier")
    return value


def coord(p):
    need(
        isinstance(p, (list, tuple))
        and len(p) == 3
        and all(type(n) is int and abs(n) <= 65536 for n in p),
        "expected three integer coordinates",
    )
    return tuple(p)


def add(a, b):
    return tuple(i + j for i, j in zip(a, b))


def rotate(p, t):
    x, y, z = p
    return ((x, y, z), (-y, x, z), (-x, -y, z), (y, -x, z))[t % 4]


def encode(obj):
    return (
        json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source(root, name):
    need(
        isinstance(name, str) and re.fullmatch(ID + r"\.(vox|json|txt)", name),
        "expected a local .vox, .txt or .json",
    )
    need(
        not re.match(r"(?i)(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])\.", name),
        "reserved filename",
    )
    path = root / name
    if not os.path.lexists(path):
        return None
    need(
        not path.is_symlink()
        and path.is_file()
        and path.stat().st_nlink == 1
        and path.stat().st_size <= 16777216,
        "invalid asset file " + name,
    )
    return path.read_bytes()


def recipe(doc, spec):
    colors = spec.get("palette", doc.get("palette", []))
    need(
        0 < len(colors) <= 255
        and all(re.fullmatch("[0-9A-Fa-f]{6}", c) for c in colors),
        "invalid palette",
    )
    lines = ["size %d %d %d" % coord(spec["size"])]
    lines.extend(f"color {i+1} {v}" for i, v in enumerate(colors))
    for box in spec["boxes"]:
        need(
            len(box) == 7 and all(type(n) is int and 0 <= n <= 255 for n in box),
            "invalid box",
        )
        lines.append("box " + " ".join(map(str, box)))
    return ("\n".join(lines) + "\n").encode()


def expand(doc):
    nodes = dict(doc["nodes"])

    def visit(prefix, group, stack):
        if "template" not in group:
            return
        key = ident(group["template"])
        need(key not in stack and "asset" not in group, "recursive or invalid template")
        for suffix, local in doc["templates"][key].items():
            name = ident(prefix + "__" + ident(suffix))
            need(
                name not in nodes and len(nodes) < 32768,
                "duplicate or excessive template instances",
            )
            item = dict(
                local,
                parent=(
                    prefix + "__" + local["parent"] if local.get("parent") else prefix
                ),
            )
            if "snap" in item:
                item["snap"] = dict(
                    item["snap"], target=prefix + "__" + item["snap"]["target"]
                )
            nodes[name] = item
            visit(name, item, stack + [key])

    for name, node in doc["nodes"].items():
        visit(name, node, [])
    return dict(doc, nodes=nodes)


def graph(doc):
    doc = expand(doc)
    size = coord(doc["size"])
    need(all(0 < n <= 16384 for n in size) and size[2] <= 2048, "invalid world size")
    assets = doc["assets"]
    nodes = doc["nodes"]
    need(
        0 < len(assets) <= (4096 if doc.get("partitioned") is True else 256)
        and 0 < len(nodes) <= 32768,
        "invalid scene count",
    )
    need(
        len({k.lower() for k in assets}) == len(assets),
        "case insensitive asset collision",
    )
    deps = {}
    for name, spec in assets.items():
        ident(name)
        need(
            not re.fullmatch("(?i)CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", name),
            "reserved asset",
        )
        need(
            ("source" in spec) != ("boxes" in spec),
            "one source or box recipe per prefab",
        )
        for key, p in spec.get("anchors", {}).items():
            ident(key)
            coord(p)
        stitch.validate_ports(spec, ident)
        deps["build:" + name] = []
    used = set()
    for name, spec in nodes.items():
        ident(name)
        parent = spec.get("parent")
        if parent:
            need(
                parent in nodes and "asset" not in nodes[parent],
                "expected parent group " + str(parent),
            )
        a = spec.get("asset")
        need(a is None or a in assets, "undeclared prefab " + str(a))
        t = spec.get("turns", 0)
        need(type(t) is int and 0 <= t < 4, "turns must be 0..3")
        coord(spec.get("at", ORIGIN))
        task = []
        if a:
            task.append("build:" + a)
        if parent:
            task.append("place:" + parent)
        if "snap" in spec:
            link = spec["snap"]
            target = link["target"]
            need(
                target in nodes and a and "asset" in nodes[target],
                "snap needs two asset instances",
            )
            need("at" not in spec, "snapped placement cannot have at")
            for asset, key in [(a, link["from"]), (nodes[target]["asset"], link["to"])]:
                need(
                    key in assets[asset].get("anchors", {}),
                    "unknown anchor " + str(key),
                )
            local = assets[a].get("ports", {}).get(link["from"])
            remote = assets[nodes[target]["asset"]].get("ports", {}).get(link["to"])
            if local or remote:
                need(
                    local and remote and "offset" not in link,
                    "typed snap requires two ports and no offset",
                )
                stitch.turns(remote, local, 0)
                stitch.claim(used, name, link["from"], target, link["to"])
            coord(link.get("offset", ORIGIN))
            task.append("place:" + target)
        deps["place:" + name] = task
    deps["validate"] = list(deps)
    deps["export"] = ["validate"]
    waves = []
    done = set()
    while len(done) < len(deps):
        wave = sorted(
            k
            for k, v in deps.items()
            if k not in done and all(dep in done for dep in v)
        )
        need(wave and len(waves) < 128, "cycle or excessive dependency depth")
        waves.append(wave)
        done.update(wave)
    return deps, waves


def plan(doc, root):
    deps, waves = graph(doc)
    missing = []
    for name, spec in doc["assets"].items():
        if "source" in spec and source(root, spec["source"]) is None:
            missing.append(name)
    blocked = {"build:" + k for k in missing}
    for wave in waves:
        blocked.update(k for k in wave if any(dep in blocked for dep in deps[k]))
    return dict(
        tasks=deps,
        waves=waves,
        missing=missing,
        blocked=sorted(blocked),
        ready=[x for x in waves[0] if x not in blocked],
    )


def poses(doc, waves):
    doc = expand(doc)
    nodes = doc["nodes"]
    placed = {}
    for wave in waves:
        for key in wave:
            if not key.startswith("place:"):
                continue
            name = key[6:]
            spec = nodes[name]
            parent = placed.get(spec.get("parent"), dict(at=ORIGIN, turns=0))
            t = (parent["turns"] + spec.get("turns", 0)) % 4
            p = add(parent["at"], rotate(spec.get("at", ORIGIN), parent["turns"]))
            if "snap" in spec:
                link = spec["snap"]
                base = placed[link["target"]]
                local = doc["assets"][spec["asset"]]["anchors"][link["from"]]
                remote = doc["assets"][base["asset"]]["anchors"][link["to"]]
                port = doc["assets"][spec["asset"]].get("ports", {}).get(link["from"])
                if port:
                    t = stitch.turns(
                        doc["assets"][base["asset"]]["ports"][link["to"]],
                        port,
                        base["turns"],
                    )
                target = add(
                    base["at"],
                    rotate(add(remote, link.get("offset", ORIGIN)), base["turns"]),
                )
                p = add(target, rotate(tuple(-v for v in local), t))
            placed[name] = dict(spec, at=p, turns=t)
    return placed


def compile_one(cli, root, folder, doc, key, cache):
    spec = doc["assets"][key]
    filename = spec.get("source", "recipe.txt")
    data = source(root, filename) if "source" in spec else recipe(doc, spec)
    need(data is not None, "missing source " + filename)
    ext = Path(filename).suffix
    stamp = digest(ext.encode() + data + cache["binary"])
    out = folder / (key + ".vox")
    glb = folder / (key + ".glb")
    prior = cache["records"].get(key, {})
    reused = False
    if prior.get("key") == stamp:
        paths = [cache["paths"][key] / "assets" / p.name for p in (out, glb)]
        if all(
            p.is_file() and digest(p.read_bytes()) == prior[p.suffix] for p in paths
        ):
            for p in paths:
                shutil.copyfile(p, folder / p.name)
            reused = True

    def run(*args):
        proc = subprocess.run([cli, *args], capture_output=True, timeout=120)
        need(
            not proc.returncode, key + ": " + proc.stderr.decode(errors="replace")[:400]
        )

    if ext != ".vox":
        src = out.with_suffix(ext)
        src.write_bytes(data)
    if not reused:
        if ext == ".vox":
            out.write_bytes(data)
        else:
            run("scene" if ext == ".json" else "build", src, out)
        run("game", out, glb, "0")
    model = parse_vox(out.read_bytes())
    info = {
        "key": stamp,
        ".vox": digest(out.read_bytes()),
        ".glb": digest(glb.read_bytes()),
        "size": model["size"],
        "voxels": len(model["xyz"]) // 4,
        "reused": reused,
        "anchors": spec.get("anchors", {}),
    }
    return model, info


def columns(models, rotated, key, t):
    model = models[key]
    if (key, t) not in rotated:
        cols = {}
        for u, v, h, c in struct.iter_unpack("4B", model["xyz"]):
            # Cell indices rotate around the grid vertex, not the cell center.
            i, j, _ = rotate((u, v, h), t)
            i -= t in (1, 2)
            j -= t in (2, 3)
            cols[i, j] = cols.get((i, j), 0) | (1 << h)
        rotated[key, t] = cols
    cols = rotated[key, t]
    return cols


def validate(doc, placed, models, spatial=None):
    size = doc["size"]
    occupancy = {}
    chunks = {}
    rotated = {}
    errors = []
    overlap = 0
    contacts = {}
    instances = 0
    voxels = 0
    for name, node in placed.items():
        if "asset" not in node:
            continue
        instances += 1
        key, t = node["asset"], node["turns"]
        x, y, z = node["at"]
        model = models[key]
        voxels += len(model["xyz"]) // 4
        need(voxels <= 32000000, "world exceeds 32 million instantiated voxels")
        cols = columns(models, rotated, key, t)
        region = set()
        support = []
        invalid = False
        invalid_overlap = False
        for (u, v), bits in cols.items():
            i, j = x + u, y + v
            if not (
                0 <= i < size[0]
                and 0 <= j < size[1]
                and z >= 0
                and z + bits.bit_length() <= size[2]
            ):
                invalid = True
                continue
            mask = bits << z
            prev = occupancy.get((i, j), 0)
            if mask & prev:
                if not invalid_overlap:
                    invalid_overlap = True
                    errors.append(
                        dict(
                            instance=name,
                            reason="overlap",
                            at=[
                                i,
                                j,
                                ((mask & prev) & -(mask & prev)).bit_length() - 1,
                            ],
                        )
                    )
                overlap += (mask & prev).bit_count()
            occupancy[i, j] = prev | mask
            region.add((i // 128, j // 128))
            support.append((i, j, mask))
        if invalid:
            errors.append(dict(instance=name, reason="outside world"))
        for i, j in sorted(region):
            chunks.setdefault(f"{i}_{j}", []).append(name)
        contacts[name] = support
        link = node.get("snap")
        if link and link["from"] in doc["assets"][key].get("ports", {}):
            if not stitch.touching(
                node,
                placed[link["target"]],
                doc["assets"],
                models,
                rotated,
                columns,
                rotate,
                add,
            ):
                errors.append(dict(instance=name, reason="gap at port"))
    # Only count external support. A column cannot support itself.
    clouds = {key for key, spec in doc["assets"].items() if nature.is_cloud(spec)}
    for name, cols in contacts.items():
        if placed[name]["asset"] in clouds:
            continue
        if not any(
            mask & 1 or ((mask >> 1) & ~mask & occupancy[i, j]) for i, j, mask in cols
        ):
            errors.append(dict(instance=name, reason="no vertical support"))
    if spatial is not None:
        spatial.update(
            atlas.survey(
                doc,
                placed,
                models,
                contacts,
                occupancy,
                chunks,
                spatial.pop("prior"),
                spatial.pop("records"),
            )
        )
    need(instances, "empty world")
    return (
        dict(
            size=size,
            instances=instances,
            assets=len(models),
            voxels=voxels,
            snapped=sum("snap" in v for v in placed.values()),
            chunks=len(chunks),
            overlaps=overlap,
            issues=len(errors),
            examples=errors[:24],
        ),
        chunks,
    )


def assemble(
    cli,
    root,
    doc,
    dest,
    reuse=None,
    jobs=4,
    target=None,
    formats=("vox", "glb", "png"),
    notify=lambda *a: None,
    check=False,
    steps=None,
    routes=None,
    network=None,
    landscape=None,
    partition=None,
):
    need(
        sum(x is not None for x in (target, steps, routes, network, landscape)) <= 1,
        "choose target, stitch, route, network or nature",
    )
    if partition is not None:
        need(
            all(x is None for x in (steps, routes, network, landscape, target)),
            "atlas accepts only its own edit request",
        )
        before = poses(doc, graph(dict(doc, partitioned=True))[1])
        doc = atlas.prepare(doc, partition, ident)
        landscape = partition.get("generate")
        if landscape is not None:
            need(
                "area" in partition and "urban" not in landscape,
                "use a bounded nature layer",
            )
    segmented = doc.get("partitioned") is True
    budget = 16777216 if segmented else 4194304
    scatter = (
        landscape is not None
        and isinstance(landscape.get("plants"), dict)
        and "ground" in landscape["plants"]
    )
    if landscape is not None and not scatter:
        doc, landscape_report = nature.generate(doc, landscape, ident)
    schedule = plan(doc, root)
    keys = sorted(doc["assets"]) if not target else [ident(target)]
    need(
        1 <= jobs <= 16 and (check or not os.path.lexists(dest)),
        "use 1..16 jobs and a fresh output directory",
    )
    cache = dict(binary=hashlib.sha256(cli.read_bytes()).digest(), records={}, paths={})
    for path in (reuse if isinstance(reuse, list) else [reuse]):
        if path:
            previous = json.loads((path / "manifest.json").read_bytes())["assets"]
            cache["records"].update(previous)
            cache["paths"].update(dict.fromkeys(previous, path))
    models = {}
    records = {}
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "world"
        folder = stage / "assets"
        folder.mkdir(parents=True)
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            pending = {
                k: pool.submit(compile_one, cli, root, folder, doc, k, cache)
                for k in keys
            }
            for k, future in pending.items():
                try:
                    models[k], records[k] = future.result()
                except Exception as e:
                    raise ValueError("build:" + k + " failed: " + str(e)) from e
                need(
                    sum(v["voxels"] for v in records.values()) <= budget,
                    "world library exceeds voxel budget",
                )
                notify(len(records), len(keys) + 2, "built " + k)
        nodes = {}
        chunks = {}
        report = {}
        if not target:
            placed = poses(doc, schedule["waves"])
            if scatter:
                doc, landscape_report = nature.generate(
                    doc, landscape, ident, (placed, models, columns)
                )
                schedule = plan(doc, root)
                placed = poses(doc, schedule["waves"])
                for k in sorted(doc["assets"].keys() - models.keys()):
                    models[k], records[k] = compile_one(
                        cli, root, folder, doc, k, cache
                    )
                need(
                    sum(v["voxels"] for v in records.values()) <= budget,
                    "world library exceeds voxel budget",
                )
                models = dict(sorted(models.items()))
            if steps is not None:
                doc, stats = stitch.solve(
                    doc, placed, models, steps, columns, rotate, add, coord, ident
                )
                schedule = plan(doc, root)
                placed = poses(doc, schedule["waves"])
            if routes is not None:
                doc, paths = routing.solve(
                    doc, placed, models, routes, columns, rotate, add, coord, ident
                )
                schedule = plan(doc, root)
                placed = poses(doc, schedule["waves"])
            if network is not None:
                planner = terrain if "terrain" in network else streets
                doc, roadmap, extra = planner.solve(
                    doc, placed, models, network, columns, rotate, add, coord, ident
                )
                schedule = plan(doc, root)
                placed = poses(doc, schedule["waves"])
                for k in extra:
                    models[k], records[k] = compile_one(
                        cli, root, folder, doc, k, cache
                    )
                need(
                    sum(v["voxels"] for v in records.values()) <= budget,
                    "network exceeds library budget",
                )
                models = dict(sorted(models.items()))
            if partition is not None:
                atlas.scope(before, placed, models, partition.get("area"))
            prior = reuse[-1] if isinstance(reuse, list) and reuse else reuse
            spatial = (
                dict(prior=prior, records=records) if segmented and not check else None
            )
            report, chunks = validate(doc, placed, models, spatial)
            if landscape is not None:
                nature.verify(landscape_report, placed, models, columns)
                report["nature"] = landscape_report
            if network is not None:
                planner.verify(roadmap, placed, models, columns)
                report["network"] = roadmap
            if routes is not None:
                report["routes"] = paths
            if steps is not None:
                report["stitch"] = stats
            if check:
                return report
            need(not report["issues"], json.dumps(report))
            notify(len(keys) + 1, len(keys) + 2, "validated")
            nodes = {k: v for k, v in placed.items() if "asset" in v}
            if segmented:
                prior = reuse[-1] if isinstance(reuse, list) and reuse else reuse
                report["atlas"] = atlas.export(
                    stage, doc, models, nodes, records, chunks, prior, spatial
                )
                need(
                    report["atlas"]["voxels"] == report["voxels"],
                    "partition volume mismatch",
                )
                formats = [f for f in formats if f != "vox"]
            export_scene(stage, models, nodes, doc["size"], formats)
            if "png" in formats and (
                not segmented or doc["size"][0] * doc["size"][1] <= 16777216
            ):
                overview(stage / "overview.png", models, nodes, doc["size"])
        report.update(
            reused=sum(v["reused"] for v in records.values()),
            compiled=sum(not v["reused"] for v in records.values()),
        )
        for name, data in [
            ("scene", doc),
            ("plan", schedule),
            ("chunks", chunks),
            ("report", report),
            ("manifest", dict(size=doc["size"], assets=records, instances=nodes)),
        ]:
            (stage / (name + ".json")).write_bytes(encode(data))
        stage.rename(dest)
    return report


def schema(**fields):
    return dict(
        type="object",
        required=list(fields),
        additionalProperties=False,
        properties={k: dict(type=v) for k, v in fields.items()},
    )


S = "string"
O = "object"
edit = dict(source=S, output=S)
READ_ONLY = {
    "voxelier_stream",
    "voxelier_spatial",
    "voxelier_tasks",
    "voxelier_compose",
    "voxelier_validate_world",
}
SPECS = {
    "voxelier_stream": (
        "Load ordered Atlas region keys via query.steps (capacity and budget in bytes), or query.action seams, history, diff. Set against for comparisons.",
        schema(source=S, query=O),
    ),
    "voxelier_revision": (
        "Publish a fresh Atlas snapshot. request.action edit uses patch, merge uses source as common base with left and right, restore uses version. Check published and conflicts.",
        schema(source=S, output=S, request=O),
    ),
    "voxelier_spatial": (
        "Query a built atlas directory by area [x,y,width,depth], kind and limit, or add to (second area) for road access candidates.",
        schema(source=S, query=O),
    ),
    "voxelier_atlas": (
        "Build a fresh atlas directory from scene JSON or an earlier atlas directory. request accepts libraries, tags, area, put, remove and generate.",
        schema(source=S, output=S, request=O),
    ),
    "voxelier_nature": (
        "Generate seeded mountains, river, plants, clouds and biomes with lakes, waterfalls and caves. Pass area [x,y,width,depth] and layer objects under landscape. Set biomes.evolution with iterations, catchment, blend and sites [town, farm, port] for automatic drainage and placement. Use population instead of sites to plan a connected settlement on an 80..256 voxel area. For a fortified river district use landscape.urban with population and two surveyed links, a 104x104 area and a source scene. Increase population with the same key to grow.",
        dict(schema(output=S, landscape=O, source=S), required=["output", "landscape"]),
    ),
    "voxelier_network": (
        "Build shared arterial roads, feeders, junctions and water crossings. Supply network {key,pitch,entrances,links,water,colors}. Add terrain {ground,excavate} for graded links {from,to,mode}. Write resolved JSON.",
        schema(**edit, network=O),
    ),
    "voxelier_route": (
        "Lay horizontal paths using A* and directed tiles. Each route needs key, kind, pitch, modules, start and end XYZ centers. Optional startFace/endFace constrain travel.",
        schema(**edit, routes="array"),
    ),
    "voxelier_stitch": (
        "Connect ordered steps {key,asset,target?,near?,from?,to?} via compatible ports. Write resolved JSON.",
        schema(**edit, steps="array"),
    ),
    "voxelier_plan": (
        "Save a structural brief (size, assets, nodes) as new JSON and derive task waves.",
        schema(brief=O, output=S),
    ),
    "voxelier_tasks": (
        "Inspect dependencies, missing prefab sources and ready work.",
        schema(source=S),
    ),
    "voxelier_prefab": (
        "Define or replace a prefab (source filename or size and boxes) in a fresh scene JSON.",
        schema(**edit, key=S, spec=O),
    ),
    "voxelier_anchor": (
        "Set a local grid anchor on a prefab in a fresh scene JSON.",
        schema(**edit, key=S, anchor=S, point="array"),
    ),
    "voxelier_place": (
        "Add or update an instance or group (asset, parent, at, turns).",
        schema(**edit, key=S, spec=O),
    ),
    "voxelier_snap": (
        "Attach key to another instance via link {from,target,to,offset}.",
        schema(**edit, key=S, link=O),
    ),
    "voxelier_compose": (
        "Resolve world poses of all groups and instances.",
        schema(source=S),
    ),
    "voxelier_validate_world": (
        "Compile and check bounds, overlap and contact.",
        schema(source=S),
    ),
    "voxelier_overview": (
        "Render validated world to a new top-down PNG.",
        schema(**edit),
    ),
    "voxelier_export_world": (
        "Write validated scene to a fresh .vox or .glb.",
        schema(**edit),
    ),
}


def execute(root, cli, name, args, notify=lambda *a: None):
    action = name.removeprefix("voxelier_")
    if action == "stream":
        return revisions.inspect(root, args["source"], args["query"])
    if action == "revision":
        return revisions.publish(
            root, cli, args["source"], args["output"], args["request"], notify
        )
    if action in ("atlas", "spatial"):
        src = args["source"]
        prior = None
        if not src.endswith(".json"):
            prior = root / ident(src)
            need(
                prior.is_dir() and prior.resolve() == root.resolve() / src,
                "invalid atlas directory",
            )
            if action == "spatial":
                return atlas.query(prior, args["query"])
            for p in prior.rglob("*"):
                need(
                    not p.is_symlink()
                    and p.resolve() == root.resolve() / p.relative_to(root)
                    and (p.is_dir() or p.stat().st_nlink == 1),
                    "invalid cache entry",
                )
            doc = json.loads(atlas.readfile(prior / "scene.json"))
        else:
            need(action == "atlas", "query an atlas directory")
            doc = json.loads(source(root, src))
        output = ident(args["output"])
        result = assemble(
            cli,
            root,
            doc,
            root / output,
            reuse=prior,
            notify=notify,
            partition=args["request"],
        )
        return dict(result, output=output)
    if action == "nature" and "source" not in args:
        doc = {}
    elif action == "plan":
        doc = args["brief"]
    else:
        need(args["source"].endswith(".json"), "expected JSON")
        doc = json.loads(source(root, args["source"]))
    if action in ("place", "prefab", "anchor", "snap"):
        key = ident(args["key"])
        if action == "anchor":
            doc["assets"][key].setdefault("anchors", {})[ident(args["anchor"])] = coord(
                args["point"]
            )
        elif action == "snap":
            doc["nodes"][key].pop("at", None)
            doc["nodes"][key]["snap"] = args["link"]
        else:
            doc["nodes" if action == "place" else "assets"][key] = args["spec"]
    schedule = plan(doc, root) if action != "nature" else None
    if action == "tasks":
        return schedule
    if action == "compose":
        return dict(poses=poses(doc, schedule["waves"]))
    if action == "validate_world":
        return assemble(cli, root, doc, root / "unused", notify=notify, check=True)
    output = args["output"]
    ext = (
        "png"
        if action == "overview"
        else "(vox|glb)" if action == "export_world" else "json"
    )
    need(
        re.fullmatch(ID + r"\." + ext, output)
        and not re.match(r"(?i)(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])\.", output),
        "invalid output name",
    )
    need(not os.path.lexists(root / output), "output already exists")
    if action in ("stitch", "route", "network", "nature"):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "result"
            result = assemble(
                cli,
                root,
                doc,
                dest,
                formats=[],
                notify=notify,
                **{
                    k: args[k]
                    for k in ("steps", "routes", "network", "landscape")
                    if k in args
                },
            )
            data = (dest / "scene.json").read_bytes()
            need(len(data) <= 16777216, "scene too large")
    elif ext == "json":
        data = encode(doc)
        need(len(data) <= 16777216, "scene too large")
        result = dict(
            tasks=len(schedule["tasks"]),
            missing=schedule["missing"],
            ready=schedule["ready"],
        )
    else:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "result"
            fmt = output.split(".")[-1]
            need(
                not (fmt == "vox" and doc.get("partitioned")),
                "use voxelier_atlas for partitioned VOX files",
            )
            result = assemble(cli, root, doc, dest, formats=[fmt], notify=notify)
            data = (
                dest / ("overview.png" if fmt == "png" else "world." + fmt)
            ).read_bytes()
    with (root / output).open("xb") as f:
        f.write(data)
    return dict(result, output=output, sha256=digest(data))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("scene", type=Path)
    p.add_argument("output", type=Path, nargs="?")
    p.add_argument("--voxelier", type=Path)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--reuse", type=Path, action="append")
    p.add_argument(
        "--stitch", type=Path, help="JSON array of ordered auto-connection requests"
    )
    p.add_argument(
        "--route", type=Path, help="JSON array of start/end routing requests"
    )
    p.add_argument("--network", type=Path, help="street network request JSON")
    p.add_argument(
        "--nature",
        type=Path,
        help="seeded landscape request, use - as scene to start empty",
    )
    p.add_argument("--atlas", type=Path, help="partition request JSON")
    p.add_argument("--spatial", type=Path, help="query JSON against an atlas directory")
    p.add_argument(
        "--stream",
        type=Path,
        help="Atlas read operation JSON; scene argument is the workspace",
    )
    p.add_argument(
        "--revision",
        type=Path,
        help="Atlas revision JSON; scene argument is the workspace",
    )
    p.add_argument("--target")
    p.add_argument("--plan", action="store_true")
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    try:
        if a.stream or a.revision:
            need(a.stream or a.voxelier, "provide --voxelier to build a revision")
            args = json.loads((a.stream or a.revision).read_bytes())
            result = execute(
                a.scene.resolve(),
                a.voxelier.resolve() if a.voxelier else None,
                "voxelier_stream" if a.stream else "voxelier_revision",
                args,
            )
            print(json.dumps(result))
            sys.exit(0 if result.get("published", True) else 2)
        if a.spatial:
            print(json.dumps(atlas.query(a.scene, json.loads(a.spatial.read_bytes()))))
            sys.exit(0)
        d = {} if a.nature and str(a.scene) == "-" else json.loads(a.scene.read_bytes())
        if a.plan and (a.stitch or a.route or a.network or a.nature):
            p.error("routing and stitching need compiled models, remove --plan")
        if a.plan:
            print(json.dumps(plan(d, a.scene.parent)))
        else:
            need(
                a.voxelier and (a.output or a.check),
                "provide --voxelier and a fresh output",
            )
            result = assemble(
                a.voxelier.resolve(),
                a.scene.parent,
                d,
                a.output or Path("unused"),
                a.reuse,
                a.jobs,
                a.target,
                check=a.check,
                partition=json.loads(a.atlas.read_bytes()) if a.atlas else None,
                landscape=json.loads(a.nature.read_bytes()) if a.nature else None,
                network=json.loads(a.network.read_bytes()) if a.network else None,
                routes=json.loads(a.route.read_bytes()) if a.route else None,
                steps=json.loads(a.stitch.read_bytes()) if a.stitch else None,
            )
            print(json.dumps(result))
            if result.get("issues"):
                sys.exit(1)
    except Exception as exc:
        sys.exit(str(exc))
