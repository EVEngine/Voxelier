"""Rasterize MagicaVoxel scene graphs and compare them with flattened scenes."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

exe = Path(sys.argv[1]).resolve()
examples = Path(__file__).resolve().parents[1] / "examples"


def run(*args):
    return json.loads(subprocess.check_output([exe, *args], cwd=root, timeout=45))


def cells(path):
    data = path.read_bytes()
    pos = 20
    found = None
    while pos < len(data):
        tag, n, kids = struct.unpack_from("<4sII", data, pos)
        pos += 12
        chunk = data[pos : pos + n]
        pos += n
        if tag == b"XYZI":
            count = struct.unpack_from("<I", chunk)[0]
            found = {
                (x, y, z): c
                for x, y, z, c in struct.iter_unpack("BBBB", chunk[4 : 4 + count * 4])
            }
    assert found, path
    return found


def parse_graph(path):
    data = path.read_bytes()
    assert data[:4] == b"VOX " and struct.unpack_from("<I", data, 4)[0] == 200
    pos = 20
    models, nodes, layers = [], [], []
    shapes = {}
    pending = None
    while pos < len(data):
        tag, n, kids = struct.unpack_from("<4sII", data, pos)
        pos += 12
        chunk = data[pos : pos + n]
        pos += n
        if tag == b"SIZE":
            pending = {"size": list(struct.unpack("<iii", chunk))}
        elif tag == b"XYZI":
            count = struct.unpack_from("<I", chunk)[0]
            pending["cells"] = {
                (x, y, z): c
                for x, y, z, c in struct.iter_unpack("BBBB", chunk[4 : 4 + count * 4])
            }
            models.append(pending)
            pending = None
        elif tag == b"LAYR":
            layer_id = struct.unpack_from("<i", chunk)[0]
            layers.append(layer_id)
        elif tag == b"nTRN":
            node_id = struct.unpack_from("<i", chunk)[0]
            if not node_id:
                continue
            off = 4
            count = struct.unpack_from("<i", chunk, off)[0]
            off += 4
            attrs = {}
            for _ in range(count):
                klen = struct.unpack_from("<i", chunk, off)[0]
                off += 4
                key = chunk[off : off + klen].decode()
                off += klen
                vlen = struct.unpack_from("<i", chunk, off)[0]
                off += 4
                attrs[key] = chunk[off : off + vlen].decode()
                off += vlen
            child, _reserved, layer, frames = struct.unpack_from("<iiii", chunk, off)
            off += 16
            assert frames == 1
            fcount = struct.unpack_from("<i", chunk, off)[0]
            off += 4
            frame = {}
            for _ in range(fcount):
                klen = struct.unpack_from("<i", chunk, off)[0]
                off += 4
                key = chunk[off : off + klen].decode()
                off += klen
                vlen = struct.unpack_from("<i", chunk, off)[0]
                off += 4
                frame[key] = chunk[off : off + vlen].decode()
                off += vlen
            assert frame.get("_r") == "4"
            nodes.append(
                {
                    "name": attrs["_name"],
                    "child": child,
                    "layer": layer,
                    "t": [int(v) for v in frame["_t"].split()],
                }
            )
        elif tag == b"nSHP":
            node_id = struct.unpack_from("<i", chunk)[0]
            off = 4
            count = struct.unpack_from("<i", chunk, off)[0]
            off += 4
            for _ in range(count):
                klen = struct.unpack_from("<i", chunk, off)[0]
                off += 4 + klen
                vlen = struct.unpack_from("<i", chunk, off)[0]
                off += 4 + vlen
            models_n, model = struct.unpack_from("<ii", chunk, off)
            assert models_n == 1
            shapes[node_id] = model
    return models, nodes, shapes, layers


def raster(models, nodes, shapes):
    occupied = {}
    for node in nodes:
        model = models[shapes[node["child"]]]
        sx, sy, sz = model["size"]
        tx, ty, tz = node["t"]
        for (x, y, z), color in model["cells"].items():
            occupied[(tx + x - sx // 2, ty + y - sy // 2, tz + z - sz // 2)] = color
    return occupied


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for name in ("garden", "village"):
        source = examples / "scenes" / f"{name}.json"
        flat = root / f"{name}.vox"
        graph = root / f"{name}-graph.vox"
        run("scene", source, flat)
        info = run("graph", source, graph)
        scene = json.loads(source.read_text())
        assert info["models"] == len(scene["instances"])
        models, nodes, shapes, layers = parse_graph(graph)
        assert len(nodes) == len(scene["instances"])
        assert layers == list(range(len(scene["layers"])))
        assert raster(models, nodes, shapes) == cells(flat)
    hidden = json.loads((examples / "scenes" / "garden.json").read_text())
    hidden["layers"].append({"name": "off", "visible": False})
    hidden["instances"]["ghost"] = {"part": "table", "layer": "off", "at": [0, 0, 0]}
    hidden_path = root / "hidden.json"
    hidden_path.write_text(json.dumps(hidden))
    run("graph", hidden_path, root / "hidden.vox")
    models, nodes, shapes, _ = parse_graph(root / "hidden.vox")
    assert any(node["name"] == "ghost" for node in nodes)
    print("Scene graph writeback matches flattened occupancy")
