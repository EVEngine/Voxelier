"""Lossless palette remap, VOX scene graph, instanced GLB and top projection."""

import json
import math
import struct
import zlib


def ints(*v):
    return struct.pack("<" + "i" * len(v), *v)


def parse_vox(data):
    if data[:4] != b"VOX " or data[8:12] != b"MAIN":
        raise ValueError("expected VOX")
    pos = 20
    model = {"materials": {}}
    while pos < len(data):
        tag, n, kids = struct.unpack_from("<4sII", data, pos)
        pos += 12
        b = data[pos : pos + n]
        if len(b) != n or kids or tag in (b"nTRN", b"nSHP", b"nGRP"):
            raise ValueError("expected a single flat VOX prefab")
        pos += n
        if tag == b"SIZE":
            model["size"] = list(struct.unpack("<iii", b))
        elif tag == b"XYZI":
            if (
                "xyz" in model
                or len(b) <= 4
                or b[:4] != ints(len(b) // 4 - 1)
                or len(b) % 4
            ):
                raise ValueError("invalid or multiple models")
            model["xyz"] = b[4:]
        elif tag == b"RGBA":
            model["palette"] = b
        elif tag == b"MATL":
            model["materials"][struct.unpack_from("<i", b)[0]] = b[4:]
    if len(model.get("palette", b"")) != 1024 or not model.get("xyz"):
        raise ValueError("prefab needs voxels and explicit RGBA")
    return model


def chunk(tag, data):
    return tag + ints(len(data), 0) + data


def attrs(**values):
    raw = [s.encode() for pair in values.items() for s in pair]
    return ints(len(values)) + b"".join(ints(len(s)) + s for s in raw)


def vox_scene(models, nodes, size):
    colors = {}
    parts = []
    for model in models.values():
        cells = bytearray(model["xyz"])
        pal = model["palette"]
        lut = bytearray(256)
        for i in sorted(set(cells[3::4])):
            key = (pal[4 * i - 4 : 4 * i], model["materials"].get(i))
            if len(colors) >= 255 and key not in colors:
                raise ValueError("scene exceeds 255 VOX materials")
            lut[i] = colors.setdefault(key, len(colors) + 1)
        cells[3::4] = cells[3::4].translate(lut)
        parts.extend(
            [
                chunk(b"SIZE", ints(*model["size"])),
                chunk(b"XYZI", ints(len(cells) // 4) + cells),
            ]
        )
    parts.append(chunk(b"nTRN", ints(0) + attrs() + ints(1, -1, -1, 1) + attrs()))
    parts.append(
        chunk(
            b"nGRP",
            ints(1) + attrs() + ints(len(nodes), *range(2, len(nodes) * 2 + 2, 2)),
        )
    )
    parts.append(chunk(b"LAYR", ints(0) + attrs(_name="World") + ints(-1)))
    ids = {k: i for i, k in enumerate(models)}
    for i, (name, node) in enumerate(nodes.items()):
        a = node["asset"]
        t = node["turns"]
        x, y, z = (v // 2 for v in models[a]["size"])
        pivot = ((x, y, z), (-y, x, z), (-x, -y, z), (y, -x, z))[t]
        tr = " ".join(str(v + p - s // 2) for v, p, s in zip(node["at"], pivot, size))
        j = i * 2 + 2
        frame = attrs(_t=tr, _r=str((4, 17, 52, 33)[t]))
        parts.append(
            chunk(b"nTRN", ints(j) + attrs(_name=name) + ints(j + 1, -1, 0, 1) + frame)
        )
        parts.append(chunk(b"nSHP", ints(j + 1) + attrs() + ints(1, ids[a]) + attrs()))
    parts.append(chunk(b"RGBA", b"".join(c for c, m in colors).ljust(1024, b"\0")))
    for (c, m), i in colors.items():
        if m:
            parts.append(chunk(b"MATL", ints(i) + m))
    body = b"".join(parts)
    return b"VOX " + ints(200) + b"MAIN" + ints(0, len(body)) + body


def glb_scene(folder, models, nodes):
    doc = dict(
        asset=dict(version="2.0", generator="Voxelier"),
        scene=0,
        scenes=[dict(nodes=list(range(len(nodes))))],
        nodes=[],
        meshes=[],
        materials=[],
        accessors=[],
        bufferViews=[],
    )
    buf = bytearray()
    extensions = set()
    ids = {}
    for key in models:
        raw = (folder / (key + ".glb")).read_bytes()
        n = struct.unpack_from("<I", raw, 12)[0]
        src = json.loads(raw[20 : 20 + n])
        extensions.update(src.get("extensionsUsed", []))
        base = len(doc["accessors"])
        for a in src["accessors"]:
            a["bufferView"] += len(doc["bufferViews"])
            doc["accessors"].append(a)
        for view in src["bufferViews"]:
            view["byteOffset"] = view.get("byteOffset", 0) + len(buf)
            doc["bufferViews"].append(view)
        buf.extend(raw[28 + n :])
        (mesh,) = src["meshes"]
        mesh["name"] = key
        for p in mesh["primitives"]:
            p["indices"] += base
            p["attributes"] = {k: v + base for k, v in p["attributes"].items()}
            mat = src["materials"][p["material"]]
            if mat not in doc["materials"]:
                doc["materials"].append(mat)
            p["material"] = doc["materials"].index(mat)
        ids[key] = len(doc["meshes"])
        doc["meshes"].append(mesh)
    for name, node in nodes.items():
        x, y, z = node["at"]
        angle = node["turns"] * math.pi / 4
        doc["nodes"].append(
            dict(
                name=name,
                mesh=ids[node["asset"]],
                translation=[x, z, -y],
                rotation=[0, math.sin(angle), 0, math.cos(angle)],
            )
        )
    if extensions:
        doc["extensionsUsed"] = sorted(extensions)
    doc["buffers"] = [dict(byteLength=len(buf))]
    data = json.dumps(doc, separators=(",", ":")).encode()
    data += b" " * (-len(data) % 4)
    return (
        b"glTF"
        + ints(2, 28 + len(data) + len(buf), len(data))
        + b"JSON"
        + data
        + ints(len(buf))
        + b"BIN\0"
        + buf
    )


def export_scene(stage, models, nodes, size, formats):
    if "vox" in formats:
        (stage / "world.vox").write_bytes(vox_scene(models, nodes, size))
    if "glb" in formats:
        (stage / "world.glb").write_bytes(glb_scene(stage / "assets", models, nodes))


def overview(path, models, nodes, size):
    from array import array

    w, h, _ = size
    if w * h > 16777216:
        raise ValueError("overview exceeds 16 MP")
    heights = array("h", [-1]) * (w * h)
    rgb = bytearray(w * h * 3)
    tops = {}
    for node in nodes.values():
        x, y, z = node["at"]
        k, t = node["asset"], node["turns"]
        if (k, t) not in tops:
            cols = {}
            pal = models[k]["palette"]
            for u, v, q, c in struct.iter_unpack("4B", models[k]["xyz"]):
                a, b = ((u, v), (-v - 1, u), (-u - 1, -v - 1), (v, -u - 1))[t]
                i = a - b * w
                if i not in cols or q > cols[i][0]:
                    cols[i] = (q, pal[c * 4 - 4 : c * 4 - 1])
            tops[k, t] = cols
        for offset, (q, col) in tops[k, t].items():
            i = x + (h - 1 - y) * w + offset
            if z + q > heights[i]:
                heights[i] = z + q
                rgb[3 * i : 3 * i + 3] = col

    def block(tag, b):
        return (
            struct.pack(">I", len(b)) + tag + b + struct.pack(">I", zlib.crc32(tag + b))
        )

    scan = b"".join(b"\0" + rgb[i : i + 3 * w] for i in range(0, len(rgb), 3 * w))
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + block(b"IHDR", struct.pack(">2I5B", w, h, 8, 2, 0, 0, 0))
        + block(b"IDAT", zlib.compress(scan))
        + block(b"IEND", b"")
    )
