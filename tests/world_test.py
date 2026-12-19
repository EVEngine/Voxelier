"""World integration and optional full Saltwind acceptance."""

import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo / "tools"))
import world as w

cli = Path(sys.argv[1]).resolve()


def readback(dest):
    manifest = json.loads((dest / "manifest.json").read_bytes())
    assets = manifest["assets"]
    nodes = manifest["instances"]
    inspected = json.loads(
        subprocess.check_output([cli, "inspect", dest / "world.vox"])
    )
    assert len(inspected["models"]) == len(assets)
    glb = (dest / "world.glb").read_bytes()
    n = struct.unpack_from("<I", glb, 12)[0]
    gltf = json.loads(glb[20 : 20 + n])
    assert len(gltf["nodes"]) == len(nodes) and len(gltf["meshes"]) == len(assets)
    for i in gltf["nodes"]:
        ref = nodes[i["name"]]
        x, y, z = ref["at"]
        assert i["translation"] == [x, z, -y]
        assert gltf["meshes"][i["mesh"]]["name"] == ref["asset"]
    vox = (dest / "world.vox").read_bytes()
    pos = 20
    frames = {}
    shapes = {}

    def number():
        nonlocal pos
        pos += 4
        return struct.unpack_from("<i", vox, pos - 4)[0]

    def string():
        nonlocal pos
        size = number()
        pos += size
        return vox[pos - size : pos].decode()

    def attrs():
        return {string(): string() for _ in range(number())}

    while pos < len(vox):
        tag = vox[pos : pos + 4]
        pos += 4
        size = number()
        assert number() == 0
        end = pos + size
        if tag == b"nTRN":
            index = number()
            info = attrs()
            child = number()
            number()
            number()
            assert number() == 1
            frame = attrs()
            if index:
                frames[info["_name"]] = (child, frame)
        if tag == b"nSHP":
            index = number()
            attrs()
            assert number() == 1
            shapes[index] = number()
        pos = end
    assert frames.keys() == nodes.keys()
    for name, node in nodes.items():
        child, f = frames[name]
        key = node["asset"]
        assert sorted(assets)[shapes[child]] == key
        t = node["turns"]
        assert int(f["_r"]) == [4, 17, 52, 33][t]
        x, y, z = [a // 2 for a in assets[key]["size"]]
        pivot = [(x, y, z), (-y, x, z), (-x, -y, z), (y, -x, z)][t]
        assert [
            int(v) - p + s // 2
            for v, p, s in zip(f["_t"].split(), pivot, manifest["size"])
        ] == node["at"]
    return manifest


def fails(f, reason):
    try:
        f()
    except ValueError as e:
        assert reason in str(e), str(e)
        return
    raise AssertionError(reason)


def smoke(root):
    a = dict(size=[3, 2, 1], boxes=[[0, 0, 0, 2, 1, 0, 1]], anchors=dict(top=[1, 1, 1]))
    b = dict(
        size=[1, 1, 1], boxes=[[0, 0, 0, 0, 0, 0, 1]], anchors=dict(base=[0, 0, 0])
    )
    pair = dict(
        deck=dict(asset="deck"),
        light=dict(asset="light", snap={"from": "base", "to": "top", "target": "deck"}),
    )
    doc = dict(
        size=[256, 16, 6],
        palette=["ffbb11"],
        assets=dict(deck=a, light=b),
        templates=dict(pair=pair),
        nodes=dict(
            a=dict(template="pair", at=[129, 1, 0], turns=1),
            b=dict(template="pair", at=[1, 1, 0]),
        ),
    )
    first = root / "first"
    result = w.assemble(cli, root, doc, first)
    assert result["chunks"] == 2 and result["instances"] == 4
    assert readback(first)["instances"]["a__light"]["at"] == [128, 2, 1]
    b["palette"] = ["abcdef"]
    assert w.assemble(cli, root, doc, root / "new", first)["reused"] == 1
    assert (root / "new/world.vox").read_bytes() != (first / "world.vox").read_bytes()
    for p, reason in [
        ([1, 1, 0], "overlap"),
        ([2, 3, 2], "support"),
        ([-1, 1, 0], "outside"),
    ]:
        doc["nodes"]["extra"] = dict(asset="deck", at=p)
        fails(lambda: w.assemble(cli, root, doc, root / "bad", first), reason)
        assert not (root / "bad").exists()
    doc["nodes"]["extra"] = dict(parent="extra")
    fails(lambda: w.plan(doc, root), "cycle")
    del doc["nodes"]["extra"]
    doc["assets"]["other"] = dict(source="missing.vox")
    assert w.plan(doc, root)["missing"] == ["other"]
    assert w.assemble(cli, root, doc, root / "partial", target="deck")["compiled"] == 1
    w.assemble(cli, root, doc, root / "light", target="light")
    del doc["assets"]["other"]
    assert (
        w.assemble(cli, root, doc, root / "merged", [root / "partial", root / "light"])[
            "compiled"
        ]
        == 0
    )
    fails(lambda: w.source(root, "../missing.vox"), "local")
    print("World smoke passed")


def stitching(root):
    def tile():
        return dict(
            size=[2, 2, 1],
            boxes=[[0, 0, 0, 1, 1, 0, 1]],
            anchors=dict(start=[0, 1, 0], east=[2, 1, 0], north=[1, 2, 0]),
            ports=dict(
                start=dict(kind="road", face=2, role="in"),
                east=dict(kind="road", face=0, role="out"),
                north=dict(kind="road", face=1, role="out"),
            ),
        )

    doc = dict(
        size=[4, 6, 1],
        palette=["ffddaa"],
        assets=dict(tile=tile()),
        nodes=dict(root=dict(asset="tile")),
    )
    steps = [
        dict(key="first", asset="tile", target="root", near=[2, 1, 0]),
        dict(key="second", asset="tile", target="first", to="east"),
    ]
    dest = root / "stitch"
    stats = w.assemble(cli, root, doc, dest, steps=steps)["stitch"]
    assert stats["backtracks"] == 1 and stats["rejected"]["outside"] == 1
    nodes = readback(dest)["instances"]
    assert nodes["first"]["turns"] == 1 and nodes["second"]["at"] == [2, 4, 0]
    solved = json.loads((dest / "scene.json").read_bytes())
    solved["nodes"]["duplicate"] = solved["nodes"]["first"]
    fails(lambda: w.plan(solved, root), "already occupied")
    bad = root / "noSeam"
    doc["nodes"]["block"] = dict(asset="tile", at=[2, 0, 0])
    fails(
        lambda: w.assemble(
            cli, root, doc, bad, dest, steps=[dict(steps[0], to="east")]
        ),
        "overlap",
    )
    assert not bad.exists()
    del doc["nodes"]["block"]
    doc["assets"]["tile"]["anchors"]["east"] = [2, 5, 0]
    doc["assets"]["tile"]["anchors"]["start"] = [0, 5, 0]
    fails(
        lambda: w.assemble(
            cli, root, doc, bad, dest, steps=[dict(steps[0], to="east")]
        ),
        "gap",
    )
    doc["assets"]["tile"]["ports"]["start"]["kind"] = "wall"
    fails(lambda: w.assemble(cli, root, doc, bad, dest, steps=steps), "no compatible")
    print(
        "Stitch backtracking, rotation, occupancy, collision, gap and type checks passed"
    )


def routing(root):
    def tile(face):
        return dict(
            size=[2, 2, 1],
            boxes=[[0, 0, 0, 1, 1, 0, 1]],
            anchors=dict(
                entry=[0, 1, 0], exit={0: [2, 1, 0], 1: [1, 2, 0], 3: [1, 0, 0]}[face]
            ),
            ports=dict(
                entry=dict(kind="road", face=2, role="in"),
                exit=dict(kind="road", face=face, role="out"),
            ),
        )

    doc = dict(
        size=[14, 10, 5],
        palette=["907755"],
        assets=dict(line=tile(0), left=tile(1), right=tile(3)),
        nodes=dict(block=dict(asset="line", at=[6, 4, 0])),
    )
    route = dict(
        key="lane",
        kind="road",
        modules=["line", "left", "right"],
        pitch=2,
        start=[1, 5, 0],
        end=[13, 5, 0],
    )
    dest = root / "road"
    stats = w.assemble(cli, root, doc, dest, routes=[route])["routes"]["lane"]
    assert stats["tiles"] == 9 and stats["turns"] == 2 and stats["rejected"]["overlap"]
    constrained = w.assemble(
        cli,
        root,
        doc,
        root / "east",
        dest,
        routes=[dict(route, startFace=0, endFace=0)],
    )["routes"]["lane"]
    assert constrained["tiles"] == 9 and constrained["turns"] == 4
    manifest = readback(dest)
    for part in stats["path"]:
        node = manifest["instances"][part["key"]]
        assert tuple(node["at"]) == part["at"] and node["turns"] == part["turns"]
    assert stats["path"][0]["center"] == (1, 5, 0) and stats["path"][-1]["center"] == (
        13,
        5,
        0,
    )
    bad = root / "failed"
    for change, reason in [
        (dict(end=[12, 5, 0]), "lattice"),
        (dict(modules=["line"]), "no route"),
        (dict(end=[7, 5, 0]), "no route"),
        (dict(kind="wall"), "incompatible"),
        (dict(start=[1, 5, 2], end=[13, 5, 2]), "no route"),
    ]:
        fails(
            lambda: w.assemble(
                cli, root, doc, bad, dest, routes=[dict(route, **change)]
            ),
            reason,
        )
        assert not bad.exists()
    fails(
        lambda: w.assemble(
            cli, root, doc, bad, dest, routes=[route, dict(route, key="other")]
        ),
        "no route",
    )
    assert not bad.exists()
    print("Route detour, transformed readback, unreachable goals and rollback passed")


def network(root):
    assets = dict(
        base=dict(
            size=[28, 28, 1],
            boxes=[[0, 0, 0, 27, 27, 0, 1]],
            anchors=dict(door=[2, 14, 1]),
        ),
        block=dict(size=[4, 28, 1], boxes=[[0, 0, 0, 3, 27, 0, 1]]),
    )
    doc = dict(
        size=[28, 28, 8],
        palette=["abcdef"],
        assets=assets,
        nodes=dict(square=dict(asset="base", at=[28, 0, 0], turns=1)),
    )
    colors = dict.fromkeys(["border", "main", "branch", "junction", "deck", "post"], 1)
    entrances = dict(
        south=dict(target="square", anchor="door"),
        north=[14, 26, 1],
        east=[26, 14, 1],
        west=[2, 14, 1],
        shop=[6, 22, 1],
    )
    req = dict(
        key="test",
        pitch=4,
        colors=colors,
        entrances=entrances,
        links=[["east", "west"], ["north", "south"]],
    )
    dest = root / "town"
    result = w.assemble(cli, root, doc, dest, network=req)["network"]
    assert result["counts"]["cross"] == 1 and result["counts"]["tee"] == 1
    assert result["verifiedSurfaceCells"] > 0 and result["reachable"] == 5
    readback(dest)
    doc["nodes"]["barrier"] = dict(asset="block", at=[8, 0, 1])
    bad = root / "unreachable"
    fails(lambda: w.assemble(cli, root, doc, bad, dest, network=req), "no network path")
    assert not bad.exists()
    print("Network rotated anchor, shared junctions, disconnected rollback passed")


def elevation(root):
    def solid(size):
        x, y, z = size
        return dict(size=size, boxes=[[0, 0, 0, x - 1, y - 1, z - 1, 1]])

    doc = dict(
        size=[40, 8, 20],
        palette=["998877"],
        assets=dict(hill=solid([8, 8, 9])),
        nodes=dict(ridge=dict(asset="hill", at=[16, 0, 0])),
    )
    colors = dict.fromkeys(
        ["main", "border", "ramp", "stairs", "tunnel", "deck", "post"], 1
    )
    req = dict(
        key="rise",
        pitch=8,
        clearance=5,
        colors=colors,
        terrain=dict(ground=[]),
        entrances=dict(a=[4, 4, 0], b=[36, 4, 0]),
        links=[{"from": "a", "to": "b"}],
    )
    bad = root / "protected"
    fails(lambda: w.assemble(cli, root, doc, bad, network=req), "no terrain path")
    assert not bad.exists()
    req["terrain"]["excavate"] = ["ridge"]
    dest = root / "excavation"
    result = w.assemble(cli, root, doc, dest, network=req)["network"]
    assert result["counts"]["tunnel"] == 1 and result["verifiedSurfaceCells"] == 33
    modified = json.loads((dest / "scene.json").read_bytes())
    assert modified["assets"]["hill"] == doc["assets"]["hill"]
    cut = modified["nodes"]["ridge"]["asset"]
    assert modified["assets"][cut]["boxes"] == [[0, 0, 5, 7, 7, 8, 1]]
    readback(dest)
    doc["assets"]["hill"] = solid([8, 8, 4])
    doc["nodes"]["ridge"]["at"] = [32, 0, 0]
    req["terrain"] = dict(ground=["hill"])
    req["entrances"]["b"][2] = 4
    gentle = w.assemble(cli, root, doc, root / "gentle", network=req)["network"]
    assert gentle["counts"]["ramp"] == 2 and not gentle["counts"].get("stairs")
    req["links"] = [{"from": "b", "to": "a", "mode": "foot"}]
    steep = w.assemble(cli, root, doc, root / "steep", network=req)["network"]
    assert steep["counts"]["stairs"] == 1
    print(
        "Protected excavation, retained roof, graded road and reverse stair checks passed"
    )


def disconnected_crossing(root):
    # Two straight roads cross at (20,20), but there is no way to change decks.
    doc = dict(
        size=[40, 40, 24],
        palette=["d9c296"],
        assets=dict(bank=dict(size=[8, 8, 8], boxes=[[0, 0, 0, 7, 7, 7, 1]])),
        nodes=dict(
            south=dict(asset="bank", at=[16, 0, 0]),
            north=dict(asset="bank", at=[16, 32, 0]),
        ),
    )
    req = dict(
        key="cross",
        pitch=8,
        clearance=5,
        terrain=dict(ground=["bank"]),
        colors=dict.fromkeys(
            ["main", "border", "ramp", "stairs", "tunnel", "deck", "post"], 1
        ),
        entrances=dict(
            west=[4, 20, 0], east=[36, 20, 0], north=[20, 36, 8], south=[20, 4, 8]
        ),
        links=[{"from": "west", "to": "east"}, {"from": "south", "to": "north"}],
    )
    dest = root / "crossing"
    fails(
        lambda: w.assemble(cli, root, doc, dest, network=req),
        "disconnected terrain entrances",
    )
    assert not dest.exists()
    print("Independent overpass and underpass do not create a false junction")


def landscape(root):
    request = dict(
        key="woods",
        area=[0, 0, 64, 64],
        seed=34,
        mountains=dict(height=25, peaks=3),
        river=dict(drop=8),
        plants=dict(count=9),
        clouds=dict(count=1),
    )
    dest = root / "woods"
    report = w.assemble(cli, root, {}, dest, landscape=request)
    assert report["nature"]["river"]["connectedColumns"] == 64 * 12
    readback(dest)
    replay = root / "replay"
    regen = w.assemble(cli, root, {}, replay, dest, landscape=request)
    assert regen["compiled"] == 0
    for f in ("world.vox", "world.glb", "overview.png", "scene.json"):
        assert (dest / f).read_bytes() == (replay / f).read_bytes()
    doc = json.loads((dest / "scene.json").read_bytes())
    changed, _ = w.nature.generate({}, dict(request, plants=dict(count=3)), w.ident)
    assert all(
        changed["assets"][k] == a
        for k, a in doc["assets"].items()
        if "_land_" in k or "_water_" in k
    )
    different, _ = w.nature.generate({}, dict(request, seed=12), w.ident)
    assert different["assets"]["woods_land_0_0"] != doc["assets"]["woods_land_0_0"]
    for layer in ("mountains", "river", "plants", "clouds"):
        single = dict(key="solo", area=[0, 0, 64, 64])
        single[layer] = dict(count=1) if layer == "clouds" else {}
        w.assemble(cli, root, {}, root / layer, landscape=single)
    for k in w.nature.SPECIES:
        one = dict(area=[0, 0, 32, 32], plants=dict(count=1, species=[k]))
        assert w.nature.generate({}, one, w.ident)[1]["counts"][k] == 1
    scatter = dict(
        key="new", area=[0, 0, 64, 64], plants=dict(count=4, ground=["woods_land_0_0"])
    )
    extra = root / "extra"
    built = w.assemble(cli, root, doc, extra, dest, landscape=scatter)
    assert (
        built["nature"]["plants"]["placed"] > 0 and built["reused"] == report["assets"]
    )
    merged = json.loads((extra / "scene.json").read_bytes())
    assert all(merged["nodes"][k] == v for k, v in doc["nodes"].items())
    bad = root / "badcloud"
    doc["assets"]["woods_cloud0"]["boxes"][0][-1] = 1
    fails(lambda: w.assemble(cli, root, doc, bad, dest), "invalid cloud geometry")
    assert not bad.exists()
    print(
        "Independent nature layers, seed replay, river continuity and replanting passed"
    )


def habitat(root):
    def build(**options):
        return w.nature.generate(
            {},
            dict(area=[0, 0, 64, 64], biomes=options, plants=dict(count=10)),
            w.ident,
        )

    dry = build(base="desert", density={"desert": 0})
    assert dry[1]["plants"]["placed"] == 0
    assert build(temperature=100, moisture=0) == build(temperature=100, moisture=0)
    assert (
        build(temperature=0)[1]["biomes"]["coverage"]
        != build(temperature=100, moisture=0)[1]["biomes"]["coverage"]
    )
    assert build(base="desert", species={"desert": ["cactus"]})[1]["counts"]["cactus"]
    fails(lambda: build(lakes=[dict(center=[0, 0], radius=[4, 3])]), "feature outside")


def watershed():
    cfg = json.loads((repo / "examples/evolution.json").read_bytes())

    def run(**params):
        b = dict(cfg["biomes"], evolution={**cfg["biomes"]["evolution"], **params})
        return w.nature.generate({}, dict(cfg, biomes=b), w.ident)[1]["evolution"]

    e = run()
    assert e == run()
    assert e["eroded"] == e["deposited"] + e["exported"] and e["deposited"] > 0
    assert run(iterations=0, sites=[])["eroded"] == 0
    assert e["transitionCells"] > run(blend=0, sites=[])["transitionCells"] == 0
    assert all(e["layers"][k] > 0 for k in ("ground", "understory", "canopy"))
    links = {tuple(p): tuple(q) for p, q in e["edges"]}
    for p in links:
        seen = set()
        while p in links:
            assert p not in seen and p[2] >= links[p][2]
            seen.add(p)
            p = links[p]
        assert p[1] == cfg["area"][1] + 10 and p[2] == 0
    fails(lambda: run(sites=["farm", "farm"]), "invalid settlement")
    fails(lambda: run(catchment=1440), "no drainage")


def exported_streets(dest, town):
    """Walk the published VOX road surface from the quay, independent of planner state."""
    manifest = json.loads((dest / "manifest.json").read_bytes())
    raw = (dest / "world.vox").read_bytes()
    node = manifest["instances"][town["nodes"]["streets"]]
    target = sorted(manifest["assets"]).index(node["asset"])
    pos, index = 20, 0
    while pos < len(raw):
        tag, size, _ = struct.unpack_from("<4sII", raw, pos)
        pos += 12
        if tag == b"XYZI":
            if index == target:
                a, b, c = node["at"]
                tiles = {
                    (x + a, y + b, z + c)
                    for x, y, z, _ in struct.iter_unpack(
                        "BBBB", raw[pos + 4 : pos + size]
                    )
                }
                break
            index += 1
        pos += size
    else:
        raise AssertionError("street model missing")
    pending = [
        tuple(next(b["street"] for b in town["buildings"] if b["kind"] == "port"))
    ]
    seen = set()
    while pending:
        p = pending.pop()
        if p in tiles and p not in seen:
            seen.add(p)
            x, y, z = p
            pending.extend([(x - 1, y, z), (x + 1, y, z), (x, y - 1, z), (x, y + 1, z)])
    assert len(seen) == 16 * len(town["roads"])
    assert all(tuple(b["street"]) in seen for b in town["buildings"])
    print("Published VOX reachable road voxels", len(seen))


def exported_corridor(dest):
    raw = (dest / "world.vox").read_bytes()
    m = json.loads((dest / "manifest.json").read_bytes())
    report = json.loads((dest / "report.json").read_bytes())["nature"]["urban"]
    models = []
    pos = 20
    while pos < len(raw):
        tag, size, _ = struct.unpack_from("<4sII", raw, pos)
        if tag == b"XYZI":
            models.append(memoryview(raw)[pos + 16 : pos + 12 + size])
        pos += 12 + size
    by_key = dict(zip(sorted(m["assets"]), models))
    surface = set()
    for name in report["assets"][:2] + ["heights_22", "ward_item0"]:
        node = m["instances"][name]
        assert node["turns"] == 0
        a, b, c = node["at"]
        for i, j, k, _ in struct.iter_unpack("BBBB", by_key[node["asset"]]):
            surface.add((a + i, b + j, c + k))
    roads = {
        (x + i, y + j, z)
        for x, y, z in report["roads"]
        for i in range(4)
        for j in range(4)
    }
    assert roads <= surface
    lo = min(y for x, y, z in roads)
    hi = max(y for x, y, z in roads)
    a, b = report["links"]
    allowed = roads | {tuple(a), tuple(b)}
    for x, y, z in surface:
        if a[1] < y < b[1] and not lo <= y <= hi and (x, y, z + 1) not in surface:
            allowed.add((x, y, z))
    assert allowed <= surface
    seen = set()
    todo = [tuple(a)]
    while todo:
        x, y, z = p = todo.pop()
        if p in seen or p not in allowed:
            continue
        seen.add(p)
        for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            todo.extend((x + dx, y + dy, z + dz) for dz in (-1, 0, 1))
    assert tuple(b) in seen and roads <= seen
    assert all(tuple(lot["street"]) in seen for lot in report["buildings"])
    print("Published corridor", len(seen), len(report["buildings"]))


def atlas_test(root):
    # A rotated beam straddles the tile boundary. A second page is required
    # even when each individual material table would fit in one VOX file.
    assets = {}
    nodes = {}
    for i in range(257):
        assets[f"p{i}"] = dict(
            size=[1, 1, 1], palette=[f"{i+1:06x}"], boxes=[[0, 0, 0, 0, 0, 0, 1]]
        )
        nodes[f"n{i}"] = dict(asset=f"p{i}", at=[i % 100, i // 100, 0])
    assets["beam"] = dict(
        size=[1, 4, 1], palette=["ff0000"], boxes=[[0, 0, 0, 0, 3, 0, 1]]
    )
    nodes["beam"] = dict(asset="beam", at=[130, 4, 0], turns=1)
    doc = dict(size=[256, 128, 8], assets=assets, nodes=nodes)
    dest = root / "pages"
    result = w.assemble(cli, root, doc, dest, partition={})
    assert result["atlas"]["pages"] == 3 and result["atlas"]["voxels"] == 261
    for file in (dest / "regions").glob("*/*.vox"):
        assert (
            len(json.loads(subprocess.check_output([cli, "inspect", file]))["models"])
            <= 256
        )
    assert w.atlas.query(dest, dict(area=[128, 4, 2, 1]))["total"] == 1
    fails(
        lambda: w.assemble(
            cli,
            root,
            doc,
            root / "illegal",
            dest,
            partition=dict(area=[0, 0, 128, 128], remove=["beam"]),
        ),
        "outside region",
    )
    print("Atlas model and material paging, rotated seam and edit bounds passed")


def settlement():
    cfg = json.loads((repo / "examples/settlement.json").read_bytes())

    def generate(n):
        cfg["biomes"]["evolution"]["population"] = n
        return w.nature.generate({}, cfg, w.ident)[1]["evolution"]["settlement"]

    large = generate(60)
    assert large == generate(60)
    for town, n in ((large, 60), (generate(17), 17)):
        kinds = [b["kind"] for b in town["buildings"]]
        assert kinds.count("house") == (n + 4) // 5 and n <= town["capacity"] < n + 5
        assert set(kinds) == {"house", "market", "farm", "gate", "port", "workshop"}
        assert kinds.count("farm") == (n + 39) // 40
        roads = {tuple(p) for p in town["roads"]}
        for b in town["buildings"]:
            x, y, z = b["street"]
            assert (x // 4 * 4, y // 4 * 4, z) in roads
    fails(lambda: generate(500), "no connected settlement")
    fails(lambda: generate(0), "expected integer")


def harbor(root):
    scene = root / "port.json"
    subprocess.run([sys.executable, repo / "examples/harbor.py", scene], check=True)
    doc = json.loads(scene.read_bytes())
    dest = root / "port"
    report = w.assemble(cli, root, doc, dest)
    manifest = readback(dest)
    assert (
        report["instances"] >= 1000 and report["chunks"] == 64 and not report["issues"]
    )
    used = {v["asset"] for v in manifest["instances"].values()}
    geometry = set()
    for key in used:
        cells = w.parse_vox((dest / "assets" / (key + ".vox")).read_bytes())["xyz"]
        geometry.add(
            w.digest(
                b"".join(sorted(cells[i : i + 3] for i in range(0, len(cells), 4)))
            )
        )
    assert len(geometry) >= 100
    coast, links = root / "coast.json", root / "links.json"
    subprocess.run(
        [sys.executable, repo / "examples/harbor_stitch.py", scene, coast, links],
        check=True,
    )
    joined = root / "joined"
    job = w.assemble(
        cli,
        root,
        json.loads(coast.read_bytes()),
        joined,
        dest,
        steps=json.loads(links.read_bytes()),
    )
    assert (
        job["compiled"] == 2
        and job["instances"] == report["instances"] + 22
        and len(job["stitch"]["connections"]) == 22
    )
    assert readback(joined)["instances"]["walk208"]["turns"] == 3
    print("Saltwind 22 connections passed")
    layout, request = root / "layout.json", root / "network.json"
    subprocess.run(
        [
            sys.executable,
            repo / "examples/harbor_network.py",
            joined / "scene.json",
            layout,
            request,
        ],
        check=True,
    )
    net = root / "network"
    network_doc = json.loads(layout.read_bytes())
    demand = json.loads(request.read_bytes())
    built = w.assemble(cli, root, network_doc, net, joined, network=demand)
    graph = built["network"]
    assert (
        graph["reachable"] == len(demand["entrances"])
        and graph["verifiedSurfaceCells"] > 0
    )
    assert graph["bridgeSpans"] >= 1 and all(
        graph["counts"][k] > 0 for k in ("main", "branch", "cross", "tee", "bridge")
    )
    manifest = readback(net)
    for tile in graph["tiles"]:
        instance = manifest["instances"][tile["key"]]
        anchors = manifest["assets"][instance["asset"]]["anchors"]
        assert set(anchors) == {
            d
            for i, d in enumerate(("east", "north", "west", "south"))
            if tile["mask"] & (1 << i)
        }
    print("Harbor network", graph["counts"], graph["reachable"], "entrances")
    heights, grade = root / "heights.json", root / "grade.json"
    subprocess.run(
        [
            sys.executable,
            repo / "examples/harbor_heights.py",
            net / "scene.json",
            heights,
            grade,
        ],
        check=True,
    )
    raised = root / "raised"
    design = json.loads(heights.read_bytes())
    spec = json.loads(grade.read_bytes())
    elevation_report = w.assemble(cli, root, design, raised, net, network=spec)
    topo = elevation_report["network"]
    assert (
        topo["reachable"] == len(spec["entrances"])
        and topo["crossings"] > 0
        and topo["excavated"] == ["ridge"]
    )
    assert all(topo["counts"][k] > 0 for k in ("viaduct", "tunnel", "ramp", "stairs"))
    assert any(len(set(tile.get("sampledGround", []))) > 1 for tile in topo["tiles"])
    instances = readback(raised)["instances"]
    overlap = [tile for tile in topo["tiles"] if tile["center"][:2] == (1124, 564)]
    assert {tile["center"][2] for tile in overlap} == {7, 19}
    assert all(instances[tile["key"]]["asset"] for tile in overlap)
    print(
        "Highland",
        topo["counts"],
        topo["crossings"],
        topo["verifiedSurfaceCells"],
        "verified cells",
    )
    reserve = root / "reserve"
    alpine = json.loads((raised / "scene.json").read_bytes())
    natural = json.loads((repo / "examples/nature.json").read_bytes())
    growth = w.assemble(cli, root, alpine, reserve, raised, landscape=natural)
    assert growth["reused"] == elevation_report["assets"] and not growth["issues"]
    assert growth["nature"]["river"]["connectedColumns"] == 4800
    assert growth["nature"]["plants"]["placed"] == natural["plants"]["count"]
    after = readback(reserve)["instances"]
    assert all(after[k] == node for k, node in instances.items())
    print("Saltwind nature", growth["nature"]["counts"])
    delta = root / "delta"
    req = json.loads((repo / "examples/biomes.json").read_bytes())
    enriched = w.assemble(
        cli,
        root,
        json.loads((reserve / "scene.json").read_bytes()),
        delta,
        reserve,
        landscape=req,
    )
    eco = enriched["nature"]
    b = eco["biomes"]
    assert not enriched["issues"] and enriched["reused"] == growth["assets"]
    assert (
        b["lakes"][0]["waterfall"]["connected"]
        and b["marshColumns"]
        and b["caves"][0]["verified"]
    )
    assert all(
        eco["counts"][k]
        for k in ("megalith", "mushroom", "deadwood", "palm", "willow", "cactus")
    )
    assert set(b["coverage"]) == set(w.nature.biomes.HABITATS)
    latest = readback(delta)["instances"]
    assert all(latest[k] == v for k, v in after.items())
    print("Saltwind biomes", b["coverage"], eco["plants"])
    reach = root / "reach"
    cfg = json.loads((repo / "examples/evolution.json").read_bytes())
    result = w.assemble(
        cli,
        root,
        json.loads((delta / "scene.json").read_bytes()),
        reach,
        delta,
        landscape=cfg,
    )
    assert not result["issues"] and result["reused"] == enriched["assets"]
    final = readback(reach)["instances"]
    assert all(final[k] == v for k, v in latest.items())
    info = result["nature"]["evolution"]
    assert set(info["sites"]) == {"town", "port", "farm"}
    for site in info["sites"].values():
        assert final[site["instance"]]["at"] == site["at"]
    assert info["verified"] and info["mouths"] and info["basinCells"]
    print("Saltwind watershed", len(info["edges"]), info["layers"])
    borough = root / "borough"
    district = json.loads((repo / "examples/settlement.json").read_bytes())
    built = w.assemble(
        cli,
        root,
        json.loads((reach / "scene.json").read_bytes()),
        borough,
        reach,
        landscape=district,
    )
    assert (
        built["reused"] == result["assets"]
        and not built["issues"]
        and not built["overlaps"]
    )
    latest = readback(borough)["instances"]
    assert all(latest[k] == v for k, v in final.items())
    town = built["nature"]["evolution"]["settlement"]
    exported_streets(borough, town)
    assert town["gateClear"] and town["verifiedEntrances"] == 18 and town["bridges"]
    assert all(k in latest for k in town["nodes"].values())
    print(
        "Saltwind settlement",
        town["verifiedEntrances"],
        len(town["roads"]),
        town["bridges"],
    )
    before = latest
    src = borough
    old = []
    for request, pop in [("urban", 65), ("growth", 100)]:
        cfg = json.loads((repo / f"examples/{request}.json").read_bytes())
        district_dest = root / request
        district_doc = json.loads((src / "scene.json").read_bytes())
        built = w.assemble(cli, root, district_doc, district_dest, src, landscape=cfg)
        assert not built["issues"] and not built["overlaps"]
        info = built["nature"]["urban"]
        assert info["population"] == pop and info["retained"] == len(old)
        assert (
            len(info["buildings"]) == pop // 5 and info["buildings"][: len(old)] == old
        )
        assert {"river", "shore", "hillside"} <= {x["zone"] for x in info["buildings"]}
        assert len(set(x["facing"] for x in info["buildings"])) >= 3
        assert info["towers"] == 8 and len(info["gates"]) == 2
        latest = readback(district_dest)["instances"]
        assert all(latest[k] == v for k, v in before.items())
        exported_corridor(district_dest)
        if old:
            assert built["compiled"] == 1
            fails(
                lambda: w.nature.generate(
                    district_doc,
                    dict(cfg, urban=dict(cfg["urban"], population=30)),
                    w.ident,
                ),
                "increase population",
            )
        src, before, old = district_dest, latest, info["buildings"]
    base = root / "atlas"
    split = root / "edit"
    request = json.loads((repo / "examples/atlas.json").read_bytes())
    atlas_result = w.assemble(
        cli,
        root,
        json.loads((src / "scene.json").read_bytes()),
        base,
        src,
        partition=request,
    )
    assert (
        atlas_result["assets"] == 272
        and atlas_result["atlas"]["voxels"] == atlas_result["voxels"]
    )
    access = w.atlas.query(
        base, json.loads((repo / "examples/access.json").read_bytes())
    )
    assert access["items"] and access["surveyed"]
    revision = w.assemble(
        cli,
        root,
        json.loads((base / "scene.json").read_bytes()),
        split,
        base,
        partition=json.loads((repo / "examples/local_edit.json").read_bytes()),
    )
    assert revision["atlas"]["semantics"]["cloud"] >= 2
    assert revision["assets"] == 274 and revision["compiled"] == 2
    assert revision["atlas"]["changed"] == ["9_6"]
    for page in (base / "regions").glob("*/*.vox"):
        if page.parent.name != "9_6":
            assert page.read_bytes() == (split / page.relative_to(base)).read_bytes()
    for folder, n in ((base, 1), (split, 0)):
        assert (
            w.atlas.query(folder, dict(area=[1176, 796, 5, 5], kind="building"))[
                "total"
            ]
            == n
        )
    print("Saltwind atlas", revision["atlas"])
    island, routes = root / "island.json", root / "routes.json"
    subprocess.run(
        [
            sys.executable,
            repo / "examples/harbor_routes.py",
            joined / "scene.json",
            island,
            routes,
        ],
        check=True,
    )
    requests = json.loads(routes.read_bytes())
    routed = root / "routed"
    result = w.assemble(
        cli, root, json.loads(island.read_bytes()), routed, joined, routes=requests
    )
    resolved = readback(routed)["instances"]
    assert result["reused"] == job["assets"] and not result["issues"]
    for req in requests:
        record = result["routes"][req["key"]]
        path = record["path"]
        assert record["turns"] >= 2 and record["rejected"]["overlap"] > 0
        assert (
            list(path[0]["center"]) == req["start"]
            and list(path[-1]["center"]) == req["end"]
        )
        for step in path:
            node = resolved[step["key"]]
            assert tuple(node["at"]) == step["at"] and node["turns"] == step["turns"]
        print(req["kind"], record["tiles"], "tiles", record["turns"], "turns")

    doc["assets"]["guildHouse0"]["boxes"].append([1, 1, 0, 1, 1, 0, 1])
    retry = root / "revision"
    result = w.assemble(cli, root, doc, retry, dest)
    assert sum(v["asset"] == "guildHouse0" for v in manifest["instances"].values()) > 1
    assert result["reused"] == len(used) - 1
    assert (retry / "world.vox").read_bytes() != (dest / "world.vox").read_bytes()
    print(
        json.dumps(
            dict(report, uniqueGeometry=len(geometry), retryReused=result["reused"])
        )
    )


with tempfile.TemporaryDirectory() as tmp:
    smoke(Path(tmp))
    stitching(Path(tmp))
    routing(Path(tmp))
    network(Path(tmp))
    elevation(Path(tmp))
    disconnected_crossing(Path(tmp))
    landscape(Path(tmp))
    habitat(Path(tmp))
    watershed()
    settlement()
    if "--harbor" in sys.argv:
        atlas_test(Path(tmp))
        harbor(Path(tmp))
