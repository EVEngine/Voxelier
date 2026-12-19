"""On-demand Atlas page reader and independent VOX border checks."""

import json
import re
import struct
from collections import OrderedDict, Counter, defaultdict
from atlas import require, sha, readfile


class Stream:
    def __init__(self, folder, capacity=4, budget=64 * 1024 * 1024):
        require(
            type(capacity) == int
            and 1 <= capacity <= 64
            and type(budget) == int
            and 1 <= budget <= 268435456,
            "invalid stream limits",
        )
        self.root = folder.resolve()
        self.catalog = json.loads(readfile(self.root / "atlas.json"))
        self.regions = self.catalog["regions"]
        self.cache = OrderedDict()
        self.used = self.peak = self.loads = self.hits = self.evictions = 0
        self.capacity, self.budget = capacity, budget

    def release(self, key):
        if key in self.cache:
            self.used -= self.cache.pop(key)["bytes"]
            self.evictions += 1

    def load(self, key):
        require(
            isinstance(key, str)
            and re.fullmatch(r"\d+_\d+", key)
            and key in self.regions,
            "unknown region",
        )
        if key in self.cache:
            self.hits += 1
            self.cache.move_to_end(key)
            return self.cache[key]
        folder = self.root / "regions" / key
        require(folder.resolve() == folder, "invalid region path")
        info = self.regions[key]
        files = [
            ("library.json", info.get("libraryHash")),
            ("spatial.json", info.get("indexHash")),
        ]
        files.extend((f"{i}.vox", p["sha256"]) for i, p in enumerate(info["pages"]))
        size = sum((folder / f).stat().st_size for f, _ in files)
        require(size <= self.budget, "region exceeds byte budget")
        while len(self.cache) >= self.capacity or self.used + size > self.budget:
            self.release(next(iter(self.cache)))
        data = []
        for f, stamp in files:
            raw = readfile(folder / f)
            require(
                stamp is None or sha(raw) == stamp,
                "region integrity failure " + key + "/" + f,
            )
            data.append(raw)
        require(sum(map(len, data)) == size, "region changed during load")
        self.cache[key] = dict(
            bytes=size, library=data[0], index=data[1], pages=data[2:]
        )
        self.loads += 1
        self.used += size
        self.peak = max(self.used, self.peak)
        return self.cache[key]

    def stats(self):
        return dict(
            loaded=self.loads,
            hits=self.hits,
            evicted=self.evictions,
            resident=list(self.cache),
            residentBytes=self.used,
            peakBytes=self.peak,
        )

    def follow(self, steps):
        require(
            isinstance(steps, list) and 1 <= len(steps) <= 256,
            "expected 1..256 region operations",
        )
        history = []
        for step in steps:
            if isinstance(step, str):
                tile = self.load(step)
                history.append(
                    dict(
                        region=step,
                        pages=len(tile["pages"]),
                        bytes=tile["bytes"],
                        resident=list(self.cache),
                    )
                )
            else:
                require(
                    isinstance(step, dict) and set(step) == {"release"},
                    "expected region or release",
                )
                self.release(step["release"])
        return dict(self.stats(), history=history)


def instances(raw, height):
    # Decode the subset written by world_formats.vox_scene. Do not use source poses.
    require(raw[:4] == b"VOX " and raw[8:12] == b"MAIN", "expected VOX scene")
    pos = 20
    models = []
    frames = {}
    shapes = {}

    def number():
        nonlocal pos
        pos += 4
        return struct.unpack_from("<i", raw, pos - 4)[0]

    def string():
        nonlocal pos
        n = number()
        require(0 <= n <= 4096, "invalid VOX string")
        pos += n
        return raw[pos - n : pos].decode()

    def attrs():
        return {string(): string() for _ in range(number())}

    while pos < len(raw):
        tag, n, kids = struct.unpack_from("<4sII", raw, pos)
        pos += 12
        end = pos + n
        require(not kids and end <= len(raw), "bad VOX chunk")
        if tag == b"SIZE":
            size = struct.unpack_from("<3i", raw, pos)
        elif tag == b"XYZI":
            require(number() * 4 + 4 == n, "bad VOX payload")
            models.append((size, memoryview(raw)[pos:end]))
        elif tag == b"nTRN":
            index = number()
            name = attrs().get("_name")
            child = number()
            if index:
                pos += 8
                require(number() == 1, "expected one frame")
                frames[child] = (name, attrs())
        elif tag == b"nSHP":
            index = number()
            attrs()
            require(number() == 1, "expected one model")
            shapes[index] = number()
        pos = end
    require(frames and frames.keys() == shapes.keys(), "incomplete VOX scene")
    for key, (name, frame) in frames.items():
        size, cells = models[shapes[key]]
        t = [4, 17, 52, 33].index(int(frame["_r"]))
        i, j, k = (s // 2 for s in size)
        a, b = ((i, j), (-j, i), (-i, -j), (j, -i))[t]
        x, y, z = map(int, frame["_t"].split())
        yield name, t, x + 64 - a, y + 64 - b, z + height // 2 - k, cells


def border(tile, height):
    meta = json.loads(tile["index"])
    sides = defaultdict(lambda: defaultdict(int))
    for page in tile["pages"]:
        for name, t, x, y, z, cells in instances(page, height):
            obj = meta[name]
            kind = obj["kind"]
            if kind == "water" and re.search("river|stream|_water", obj["asset"], re.I):
                kind = "river"
            for i, j, k, _ in struct.iter_unpack("4B", cells):
                if t == 0:
                    a, b = x + i, y + j
                elif t == 1:
                    a, b = x - j - 1, y + i
                elif t == 2:
                    a, b = x - i - 1, y - j - 1
                else:
                    a, b = x + j, y - i - 1
                require(
                    0 <= a < 128 and 0 <= b < 128 and 0 <= z + k < height,
                    "voxel outside page",
                )
                if a in (0, 127) or b in (0, 127):
                    sides[a, b][kind] |= 1 << (z + k)
                    sides[a, b]["all"] |= 1 << (z + k)
    return sides


def seams(stream):
    # Keep only the two-dimensional boundary masks after reading each region.
    edges = {}
    for key in sorted(stream.regions):
        tile = stream.load(key)
        edges[tuple(map(int, key.split("_")))] = border(tile, stream.catalog["size"][2])
    crossings = set()
    comparisons = 0
    for (x, y), left in edges.items():
        for dx, dy in ((1, 0), (0, 1)):
            right = edges.get((x + dx, y + dy))
            if right is None:
                continue
            comparisons += 1
            for p in range(128):
                a = left[127, p] if dx else left[p, 127]
                b = right[0, p] if dx else right[p, 0]
                for kind in ("road", "river", "terrain"):
                    m, n = a[kind], b[kind]
                    if not m or not n:
                        continue
                    if kind == "road":

                        def clear(mask, total):
                            return mask & ~(
                                total >> 1 | total >> 2 | total >> 3 | total >> 4
                            )

                        m, n = clear(m, a["all"]), clear(n, b["all"])
                    if m & (n if kind == "river" else (n | n << 1 | n >> 1)):
                        crossings.add((kind, x, y, dx, dy, p))
    return crossings, dict(
        adjacentPairs=comparisons,
        contacts=Counter(row[0] for row in crossings),
        stream=stream.stats(),
    )


def audit(folder, previous=None):
    current, summary = seams(Stream(folder, 2))
    if previous is not None:
        old, _ = seams(Stream(previous, 2))
        lost = sorted(old - current)
        summary.update(lost=len(lost), added=len(current - old), examples=lost[:12])
    return summary
