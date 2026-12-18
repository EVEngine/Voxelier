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
    if "--harbor" in sys.argv:
        harbor(Path(tmp))
