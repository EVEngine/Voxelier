"""Sparse 128-voxel world pages, local edits and surface queries."""

from collections import Counter, defaultdict
from pathlib import Path
import hashlib, json, re, struct
from world_formats import vox_scene


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def pack(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def region(box):
    require(
        isinstance(box, list) and len(box) == 4 and all(type(i) == int for i in box),
        "expected [x,y,width,depth]",
    )
    x, y, w, d = box
    require(
        min(x, y) >= 0 and min(w, d) > 0 and max(x + w, y + d) <= 16384,
        "invalid region",
    )
    return x, y, x + w, y + d


def prepare(doc, request, ident):
    require(
        request.keys() <= {"libraries", "area", "put", "remove", "generate", "tags"},
        "invalid atlas options",
    )
    assets = dict(doc["assets"])
    nodes = dict(doc["nodes"])
    touched = set()
    libs = dict(doc.get("libraries", {}))
    for library, items in request.get("libraries", {}).items():
        ident(library)
        for key, spec in items.items():
            label = ident(library + "_" + ident(key))
            require(label not in assets, "duplicate scoped prefab")
            assets[label] = spec
            libs[label] = library
    for key in request.get("remove", []):
        require(ident(key) in nodes, "missing instance")
        touched.add(key)
        del nodes[key]
    for key, spec in request.get("put", {}).items():
        require(
            spec.keys() <= {"asset", "at", "turns"}
            and spec.get("asset") in assets
            and "at" in spec,
            "expected absolute asset placement",
        )
        touched.add(ident(key))
        nodes[key] = spec
    for k in touched:
        if k in doc["nodes"]:
            prior = doc["nodes"][k]
            require(
                "asset" in prior
                and "snap" not in prior
                and "parent" not in prior
                and not any(
                    n.get("snap", {}).get("target") == k for n in doc["nodes"].values()
                ),
                "edit standalone instances only",
            )
    if touched or "generate" in request:
        region(request["area"])
    tags = {**doc.get("tags", {}), **request.get("tags", {})}
    require(
        all(
            k in assets
            and v
            in ("road", "terrain", "building", "water", "vegetation", "cloud", "prop")
            for k, v in tags.items()
        ),
        "invalid semantic tag",
    )
    return dict(
        doc, assets=assets, nodes=nodes, libraries=libs, tags=tags, partitioned=True
    )


def bounds(model, node):
    x, y, z = node["at"]
    a, b, c = model["size"]
    return (
        (x, y, z, x + a, y + b, z + c),
        (x - b, y, z, x, y + a, z + c),
        (x - a, y - b, z, x, y, z + c),
        (x, y - a, z, x + b, y, z + c),
    )[node["turns"]]


def scope(before, after, models, area):
    if area is None:
        return
    x, y, r, s = region(area)
    for key in before.keys() | after.keys():
        if before.get(key) == after.get(key):
            continue
        for nodes in (before, after):
            if key in nodes and "asset" in nodes[key]:
                node = nodes[key]
                a, b, _, c, d, _ = bounds(models[node["asset"]], node)
                require(
                    x <= a < c <= r and y <= b < d <= s, "edit outside region: " + key
                )


def classify(key, spec, model, tags):
    if key in tags:
        return tags[key], "tag"
    if "cloud" in spec:
        return "cloud", "generator"
    ports = spec.get("ports", {}).values()
    if any(p.get("kind") in ("street", "road") for p in ports):
        return "road", "port"
    name = key.lower()
    for kind, pattern in (
        ("prop", r"cargo|cog\d|fountain|lamp|barrel|crate|cart"),
        ("terrain", r"^(north|south)$|boulder|megalith|rock\d"),
        ("vegetation", r"cactus|deadwood|mushroom|willow|palm"),
        ("road", r"jetty|_port$|^walk$"),
        ("road", r"street|road|bridge|ramp_|viaduct|_part\d+|_main_|_branch_|walkway"),
        ("water", r"tide|stream|water|lake|cascade|marsh"),
        (
            "terrain",
            r"terrain|base\d|foothill|bank|slope|ridge|stratum|ground|_land|island",
        ),
        ("vegetation", r"oak|fir\d|birch|flowers|shrub|pine|tree|maple|reeds"),
        (
            "building",
            r"hall|house|homes|residential|tower|mill|keep|gate|civic|chapel|stall|citadel|workshop|town|farm|beacon|warehouse",
        ),
    ):
        if re.search(pattern, name):
            return kind, "name"
    a, b, c = model["size"]
    if min(a, b) >= 16 and c * 3 <= min(a, b):
        return "terrain", "shape"
    if min(a, b) >= 5 and max(a, b) >= min(a, b) * 3 and c <= 3:
        return "road", "shape"
    if min(a, b, c) >= 6 and c >= min(a, b) * 0.5:
        return "building", "shape"
    return "prop", "fallback"


def survey(doc, placed, models, contacts, occupancy, chunks, prior, records):
    semantics = {
        k: classify(k, doc["assets"][k], model, doc.get("tags", {}))
        for k, model in models.items()
    }
    # A road frontage reads the neighboring occupancy even across a tile edge.
    # Fingerprint those dependencies as well as the local geometry.
    fingerprints = {}
    for name, cols in contacts.items():
        node = placed[name]
        key = node["asset"]
        signature = [node, records[key][".vox"], semantics[key]]
        if semantics[key][0] == "road":
            signature.append(
                [
                    (
                        occupancy[x, y],
                        occupancy.get((x + 1, y), 0),
                        occupancy.get((x - 1, y), 0),
                        occupancy.get((x, y + 1), 0),
                        occupancy.get((x, y - 1), 0),
                    )
                    for x, y, _ in cols
                ]
            )
        fingerprints[name] = sha(pack(signature))
    previous = {}
    if prior and (prior / "atlas.json").is_file():
        previous = json.loads(readfile(prior / "atlas.json"))["regions"]
    blobs = {}
    stamps = {}
    changed = []
    pending = set()
    for tile, names in sorted(chunks.items()):
        stamp = sha(pack([1, [(n, fingerprints[n]) for n in sorted(names)]]))
        stamps[tile] = stamp
        old = previous.get(tile, {})
        if old.get("indexStamp") == stamp:
            file = prior / "regions" / tile / "spatial.json"
            if (
                file.is_file()
                and file.resolve()
                == prior.resolve() / "regions" / tile / "spatial.json"
            ):
                data = readfile(file)
                if sha(data) == old.get("indexHash"):
                    blobs[tile] = data
                    continue
        pending.update(names)
        changed.append(tile)
    index = {}
    for name in sorted(pending):
        cols = contacts[name]
        node = placed[name]
        key = node["asset"]
        kind, reason = semantics[key]
        entry = index[name] = dict(
            asset=key, kind=kind, evidence=reason, bounds=bounds(models[key], node)
        )
        # Row bitmaps distinguish actual occupied cells from empty space in a prefab.
        left, bottom, _, right, top, _ = entry["bounds"]
        footprint = [0] * (top - bottom)
        for x, y, _ in cols:
            footprint[y - bottom] |= 1 << (x - left)
        entry["rows"] = footprint
        if kind != "road":
            continue
        tops = {(x, y): mask.bit_length() - 1 for x, y, mask in cols}
        edge = []
        for (x, y), z in tops.items():
            if occupancy[x, y] >> (z + 1) & 15:
                continue
            for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                if (x + dx, y + dy) in tops:
                    continue
                if occupancy.get((x + dx, y + dy), 0) >> z & 31:
                    continue
                # Require a second tread behind the frontage.
                if abs(tops.get((x - dx, y - dy), -100) - z) <= 1:
                    edge.append([x, y, z, dx, dy])
        entry["edge"] = edge
    for tile in changed:
        blobs[tile] = pack({n: index[n] for n in chunks[tile]})
    return dict(
        blobs=blobs,
        stamps=stamps,
        changed=changed,
        rows=len(pending),
        counts=Counter(semantics[placed[n]["asset"]][0] for n in contacts),
    )


def readfile(path):
    require(
        path.is_file()
        and not path.is_symlink()
        and path.stat().st_nlink == 1
        and path.stat().st_size < 134217728,
        "invalid atlas file",
    )
    return path.read_bytes()


def query(folder, q):
    require(
        q.keys() <= {"area", "to", "kind", "limit", "offset"}, "invalid spatial query"
    )
    catalog = json.loads(readfile(folder / "atlas.json"))
    index = {}
    for area in [q["area"]] + ([q["to"]] if "to" in q else []):
        x, y, r, s = region(area)
        for i in range(x // 128, (r - 1) // 128 + 1):
            for j in range(y // 128, (s - 1) // 128 + 1):
                tile = f"{i}_{j}"
                if tile in catalog["regions"]:
                    file = folder / "regions" / tile / "spatial.json"
                    require(
                        file.resolve()
                        == folder.resolve() / "regions" / tile / "spatial.json",
                        "invalid index path",
                    )
                    index.update(json.loads(readfile(file)))

    def select(area, kind):
        x, y, r, s = region(area)
        rows = []
        for name, obj in index.items():
            a, b, _, c, d, _ = obj["bounds"]
            if (
                (not kind or obj["kind"] == kind)
                and a < r
                and b < s
                and c > x
                and d > y
                and any(
                    mask & (((1 << (min(c, r) - max(a, x))) - 1) << max(0, x - a))
                    for mask in obj["rows"][max(0, y - b) : s - b]
                )
            ):
                rows.append(
                    dict(
                        name=name,
                        **{k: v for k, v in obj.items() if k not in ("edge", "rows")},
                    )
                )
        return sorted(rows, key=lambda row: row["name"])

    limit = q.get("limit", 20)
    offset = q.get("offset", 0)
    require(
        type(limit) == type(offset) == int and 1 <= limit <= 100 and offset >= 0,
        "invalid pagination",
    )
    if "to" not in q:
        rows = select(q["area"], q.get("kind"))
        return dict(
            total=len(rows),
            counts=Counter(r["kind"] for r in rows),
            items=rows[offset : offset + limit],
        )

    def exits(area):
        x, y, r, s = region(area)
        return [
            (row["name"], p)
            for row in select(area, "road")
            for p in index[row["name"]]["edge"]
            if x <= p[0] < r and y <= p[1] < s
        ]

    starts, ends = exits(q["area"]), exits(q["to"])
    require(len(starts) * len(ends) <= 4000000, "narrow access search areas")
    pairs = {}
    for source, (x, y, z, i, j) in starts:
        for target, (a, b, c, u, v) in ends:
            if (
                source == target
                or (a - x) * i + (b - y) * j <= 0
                or (x - a) * u + (y - b) * v <= 0
            ):
                continue
            distance = abs(x - a) + abs(y - b)
            if abs(z - c) > distance:
                continue
            score = distance + abs(z - c) * 2 + abs(i + u) + abs(j + v)
            pair = (source, target)
            candidate = (score, [x, y, z], [a, b, c])
            if candidate < pairs.get(pair, (10**9,)):
                pairs[pair] = candidate
    hits = [
        dict(source=k[0], target=k[1], score=v[0], links=v[1:])
        for k, v in sorted(pairs.items(), key=lambda kv: kv[1])
    ]

    # Retain surveyed links separately from unverified proposals.
    def inside(p, area):
        x, y, r, s = region(area)
        return x <= p[0] < r and y <= p[1] < s

    existing = []
    for key, points in catalog.get("links", {}).items():
        for first, second in (points, points[::-1]):
            if inside(first, q["area"]) and inside(second, q["to"]):
                existing.append(dict(district=key, links=[first, second]))
                break
    return dict(
        total=len(hits), items=hits[offset : offset + limit], surveyed=existing[:limit]
    )


def fragment(model, node, x0, y0):
    a, b, z, r, s, _ = bounds(model, node)
    x, y, _ = node["at"]
    if a >= x0 and b >= y0 and r <= x0 + 128 and s <= y0 + 128:
        return model, dict(node, at=[x - x0, y - y0, z])
    t = node["turns"]
    cells = bytearray()
    for i, j, k, c in struct.iter_unpack("4B", model["xyz"]):
        u, v = ((i, j), (-1 - j, i), (-1 - i, -1 - j), (j, -1 - i))[t]
        u += x - x0
        v += y - y0
        if 0 <= u < 128 and 0 <= v < 128:
            cells.extend((u, v, k, c))
    require(cells, "empty fragment")
    return dict(model, xyz=bytes(cells), size=[128, 128, model["size"][2]]), dict(
        asset=node["asset"], turns=0, at=[0, 0, z]
    )


def export(stage, doc, models, nodes, records, chunks, prior, spatial):
    root = stage / "regions"
    root.mkdir()
    old = {}
    if prior and (prior / "atlas.json").is_file():
        old = json.loads(readfile(prior / "atlas.json"))["regions"]
    regions = {}
    dirty = []
    for tile, names in sorted(chunks.items()):
        x, y = (int(k) * 128 for k in tile.split("_"))
        names = sorted(names)
        keys = sorted({nodes[n]["asset"] for n in names})
        stamp = sha(
            pack(
                [
                    1,
                    tile,
                    doc["size"][2],
                    [(k, records[k][".vox"]) for k in keys],
                    [(n, nodes[n]) for n in names],
                ]
            )
        )
        dst = root / tile
        dst.mkdir()
        cached = old.get(tile, {})
        pages = []
        if cached.get("stamp") == stamp:
            for i, page in enumerate(cached["pages"]):
                filename = f"{i}.vox"
                file = prior / "regions" / tile / filename
                if (
                    not file.is_file()
                    or file.is_symlink()
                    or file.resolve() != prior.resolve() / "regions" / tile / filename
                ):
                    break
                data = readfile(file)
                if sha(data) != page["sha256"]:
                    break
                (dst / filename).write_bytes(data)
            else:
                pages = cached["pages"]
        if not pages:
            dirty.append(tile)
            library = {}
            instances = {}
            colors = set()
            count = 0

            def flush():
                if not instances:
                    return
                data = vox_scene(library, instances, [128, 128, doc["size"][2]])
                filename = f"{len(pages)}.vox"
                (dst / filename).write_bytes(data)
                pages.append(
                    dict(
                        file=filename,
                        sha256=sha(data),
                        voxels=count,
                        models=len(library),
                        instances=len(instances),
                    )
                )

            for name in names:
                n = nodes[name]
                key = n["asset"]
                m, pos = fragment(models[key], n, x, y)
                label = key if m is models[key] else key + ":" + name
                if label not in library:
                    pal = m["palette"]
                    extra = {
                        (pal[i * 4 - 4 : i * 4], m["materials"].get(i))
                        for i in set(m["xyz"][3::4])
                    }
                    if len(library) >= 256 or len(colors | extra) > 255:
                        flush()
                        library, instances, colors, count = {}, {}, set(), 0
                    library[label] = m
                    colors.update(extra)
                instances[name] = dict(pos, asset=label)
                count += len(m["xyz"]) // 4
            flush()
        regions[tile] = dict(stamp=stamp, origin=[x, y, 0], pages=pages)
        manifest = dict(
            origin=[x, y, 0],
            size=[128, 128, doc["size"][2]],
            pages=pages,
            assets={
                k: dict(
                    library=doc.get("libraries", {}).get(k, "shared"),
                    sha256=records[k][".vox"],
                )
                for k in keys
            },
            instances={n: nodes[n]["asset"] for n in names},
        )
        raw = pack(manifest)
        blob = spatial["blobs"][tile]
        regions[tile].update(
            indexStamp=spatial["stamps"][tile],
            indexHash=sha(blob),
            libraryHash=sha(raw),
        )
        (dst / "library.json").write_bytes(raw)
        (dst / "spatial.json").write_bytes(blob)
    links = {
        k: v["profile"]["urban"]["links"] for k, v in doc.get("boroughs", {}).items()
    }
    (stage / "atlas.json").write_bytes(
        pack(dict(version=1, size=doc["size"], regions=regions, links=links))
    )
    return dict(
        changed=dirty,
        removed=sorted(set(old) - set(regions)),
        reused=len(regions) - len(dirty),
        pages=sum(len(r["pages"]) for r in regions.values()),
        voxels=sum(p["voxels"] for r in regions.values() for p in r["pages"]),
        semantics=spatial["counts"],
        indexChanged=spatial["changed"],
        indexedInstances=spatial["rows"],
    )
