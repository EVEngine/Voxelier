"""Deterministic search over typed horizontal sockets on the voxel grid."""


def validate_ports(asset, ident):
    for name, p in asset.get("ports", {}).items():
        ident(name)
        ident(p["kind"])
        if (
            name not in asset.get("anchors", {})
            or type(p["face"]) is not int
            or not 0 <= p["face"] < 4
            or p.get("role", "both") not in ("in", "out", "both")
        ):
            raise ValueError("invalid port " + name)


def turns(remote, local, base):
    if (
        remote["kind"] != local["kind"]
        or remote.get("role") == "in"
        or local.get("role") == "out"
    ):
        raise ValueError("incompatible ports")
    return (base + remote["face"] + 2 - local["face"]) % 4


def claim(used, name, source, target, destination):
    pair = {(name, source), (target, destination)}
    if used & pair:
        raise ValueError("port already occupied")
    used.update(pair)


def touching(node, base, assets, models, cache, columns, rotate, add):
    """Check face neighbors incident on the shared grid vertex, on either side of the seam."""
    dst = node["snap"]["to"]
    remote = assets[base["asset"]]
    direction = remote["ports"][dst]["face"] + base["turns"]
    x, y, z = add(base["at"], rotate(remote["anchors"][dst], base["turns"]))
    dx, dy, _ = rotate((1, 0, 0), direction)

    def occupied(n, u, v, h):
        a, b, c = n["at"]
        if not 0 <= h - c < 256:
            return False
        cols = columns(models, cache, n["asset"], n["turns"])
        return bool(cols.get((u - a, v - b), 0) & (1 << (h - c)))

    for side in (-1, 0):
        u = x + (side if not dx else min(dx, 0))
        v = y + (side if not dy else min(dy, 0))
        for h in (z - 1, z):
            if occupied(node, u, v, h) and occupied(base, u - dx, v - dy, h):
                return True
    return False


def solve(doc, placed, models, steps, columns, rotate, add, coord, ident):
    if not isinstance(steps, list) or not 1 <= len(steps) <= 128:
        raise ValueError("expected 1..128 stitch steps")
    assets = doc["assets"]
    size = doc["size"]
    used = set()
    grid = {}
    cache = {}
    remaining = 32000000
    stats = dict(attempts=0, backtracks=0, rejected={})
    names = set(placed)
    for step in steps:
        name = ident(step["key"])
        if name in names or step["asset"] not in assets:
            raise ValueError("duplicate instance or unknown asset " + name)
        if "target" in step and step["target"] not in names:
            raise ValueError("target must precede " + name)
        names.add(name)

    def cells(node):
        k, t = node["asset"], node["turns"]
        x, y, z = node["at"]
        if not 0 <= z < size[2]:
            raise ValueError("outside")
        for (u, v), bits in columns(models, cache, k, t).items():
            i, j = x + u, y + v
            if not (
                0 <= i < size[0]
                and 0 <= j < size[1]
                and z + bits.bit_length() <= size[2]
            ):
                raise ValueError("outside")
            yield (i, j), bits << z

    for name, node in placed.items():
        if "asset" not in node:
            continue
        remaining -= len(models[node["asset"]]["xyz"]) // 4
        if remaining < 0:
            raise ValueError("world exceeds voxel budget")
        for pos, bits in cells(node):
            if grid.get(pos, 0) & bits:
                raise ValueError("existing overlap at " + name)
            grid[pos] = grid.get(pos, 0) | bits
        link = node.get("snap")
        if link and link["from"] in assets[node["asset"]].get("ports", {}):
            claim(used, name, link["from"], link["target"], link["to"])
    if sum(len(models[s["asset"]]["xyz"]) // 4 for s in steps) > remaining:
        raise ValueError("world exceeds voxel budget")

    def candidates(s):
        choices = []
        hint = coord(s["near"]) if "near" in s else None
        local = assets[s["asset"]]
        for target in ([s["target"]] if "target" in s else sorted(placed)):
            base = placed[target]
            if "asset" not in base:
                continue
            remote = assets[base["asset"]]
            for dst, r in remote.get("ports", {}).items():
                if dst != s.get("to", dst) or (target, dst) in used:
                    continue
                point = add(base["at"], rotate(remote["anchors"][dst], base["turns"]))
                distance = sum((a - b) ** 2 for a, b in zip(point, hint)) if hint else 0
                for src, l in local.get("ports", {}).items():
                    if src != s.get("from", src):
                        continue
                    try:
                        t = turns(r, l, base["turns"])
                    except ValueError:
                        continue
                    origin = add(
                        point, rotate(tuple(-n for n in local["anchors"][src]), t)
                    )
                    choices.append((distance, target, dst, src, t, origin))
                    if len(choices) > 8192:
                        raise ValueError("too many pairs, specify target")
        return sorted(choices)

    result = {}
    deepest = 0

    def search(i):
        nonlocal deepest
        if i == len(steps):
            return True
        deepest = max(i, deepest)
        s = steps[i]
        name = s["key"]
        for _, target, dst, src, t, p in candidates(s):
            stats["attempts"] += 1
            if stats["attempts"] > 4096:
                raise ValueError("stitch search budget exceeded")
            spec = dict(
                asset=s["asset"], snap={"target": target, "to": dst, "from": src}
            )
            node = dict(spec, turns=t, at=p)
            try:
                patch = {}
                supported = False
                for pos, bits in cells(node):
                    other = grid.get(pos, 0)
                    if bits & other:
                        raise ValueError("overlap")
                    supported |= bool(bits & 1 or (bits >> 1) & other)
                    patch[pos] = bits
                if not supported:
                    raise ValueError("unsupported")
                if not touching(
                    node, placed[target], assets, models, cache, columns, rotate, add
                ):
                    raise ValueError("gap")
            except ValueError as e:
                counts = stats["rejected"]
                counts[str(e)] = counts.get(str(e), 0) + 1
                continue
            claim(used, name, src, target, dst)
            for pos, bits in patch.items():
                grid[pos] = grid.get(pos, 0) | bits
            result[name] = spec
            placed[name] = node
            if search(i + 1):
                return True
            stats["backtracks"] += 1
            del result[name], placed[name]
            used.difference_update(((name, src), (target, dst)))
            for pos, bits in patch.items():
                grid[pos] ^= bits
                if not grid[pos]:
                    del grid[pos]
        return False

    if not search(0):
        raise ValueError(
            "no compatible free placement for "
            + steps[deepest]["key"]
            + " "
            + str(stats)
        )
    return dict(doc, nodes={**doc["nodes"], **result}), dict(stats, connections=result)
