"""Generate a deterministic structural brief for the Saltwind harbor benchmark."""

import json
import random
import sys

rng = random.Random(71)
assets = {}
nodes = {}
palette = "176589 247f98 4ca8b0 b5e2d8 555769 838693 b7b3a4 dcc9a1 77924c 466744 294d40 412834 86503c b27a4d edbd75 f8e4bc 9b3540 da5640 285279 438998 ffbc3c 293848 fcf2d8 932d52 a4b95e".split()


def start():
    global boxes
    boxes = []


def b(x, y, z, X, Y, Z, c):
    assert 0 <= x <= X and 0 <= y <= Y and 0 <= z <= Z, (x, y, z, X, Y, Z, c)
    boxes.append([x, y, z, X, Y, Z, c])


def save(key):
    size = [max(a[i + 3] for a in boxes) + 1 for i in range(3)]
    assets[key] = dict(
        size=size, boxes=boxes, anchors=dict(foot=[0, 0, 0], top=[0, 0, size[2]])
    )
    return key


def put(a, x, y, z, parent=None, t=0, base=None, name=None):
    name = name or a + "_" + str(len(nodes))
    n = nodes[name] = dict(asset=a, turns=t)
    w, d, _ = assets[a]["size"]
    point = [x + w * (t == 2) + d * (t == 1), y + d * (t == 2) + w * (t == 3), z]
    if parent:
        n.update(parent=parent)
    if base:
        n.update(snap=dict(target=base, to="top", offset=point))
        n["snap"]["from"] = "foot"
    else:
        n.update(at=point)
    return name


def disk(x, y, z, r, h, c):
    for j in range(-r, r + 1):
        i = int((r * r - j * j) ** 0.5)
        b(x - i, y + j, z, x + i, y + j, z + h - 1, c)


def flag(x, y, z):
    b(x, y, z, x, y, z + 14, 12)
    b(x + 1, y, z + 7, x + 12, y, z + 13, 17)
    b(x + 1, y, z + 10, x + 10, y, z + 10, 21)


for i in range(7):
    start()
    b(0, 0, 0, 63, 63, 0, 1)
    for j in range(19):
        x, y = rng.randrange(52), rng.randrange(64)
        b(x, y, 0, x + rng.randrange(2, 12), y, 0, 2 if j else 3)
    save("tide" + str(i))
for i in range(3):
    start()
    b(0, 0, 0, 63, 63, 4, 5)
    b(0, 0, 5, 63, 63, 5, [9, 7, 8][i])
    for j in range(32):
        x, y = rng.randrange(59), rng.randrange(62)
        b(x, y, 5, x + 4, y + 1, 5, [25, 6, 7][i])
    for j in (0, 58):
        b(j, 0, 5, j + 5, 63, 5, 8)
        b(0, j, 5, 63, j + 5, 5, 8)
    save("block" + str(i))

for i in range(48):
    start()
    w = 18 + i % 6 * 2
    d = 18 + i // 6 % 4 * 2
    h = 17 + 10 * (i // 24) + i % 3 * 3
    roof = rng.choice([17, 18, 19, 20, 24])
    b(2, 2, 0, w - 2, d - 2, h, rng.choice([15, 16, 23]))
    for z in (0, h // 2, h):
        b(1, 1, z, w - 1, d - 1, z, 12 if z else 6)
    for x in (2, w // 2, w - 2):
        for y in (1, d - 1):
            b(x, y, 1, x, y, h, 13)
    for z in (4, h // 2 + 3):
        for x in (4, w - 7):
            for y in (1, d - 1):
                b(x, y, z, x + 3, y, z + 3, 22)
                b(x, y, z + 1, x + 3, y, z + 1, 21)
                b(x - 1, y, z - 1, x + 4, y, z - 1, 13)
        for x in (1, w - 1):
            for y in (4, d - 7):
                b(x, y, z, x, y + 3, z + 3, 22)
    b(w // 2 - 2, 1, 0, w // 2 + 2, 1, 7, 13)
    b(w // 2 + 1, 0, 3, w // 2 + 1, 0, 3, 21)
    for j in range(w // 2 + 1):
        b(j, 0, h + j + 1, w - j, d, h + j + 1, roof)
        if j > 1:
            b(j, 1, h + j + 1, w - j, 1, h + j + 1, 16)
            b(w // 2, 1, h + j + 1, w // 2, 1, h + j + 1, 12)
    b(4, d - 6, h + 4, 6, d - 4, h + 13, 6)
    b(3, d - 7, h + 14, 7, d - 3, h + 14, 5)
    save("guildHouse" + str(i))

for i in range(16):
    start()
    h = 12 + i * 2
    b(7, 7, 0, 9, 9, h - 6, 13)
    for j in range(3):
        disk(8, 8, h // 3 + j * (h // 4), 8 - j * 2, h // 4 + 1, [11, 10, 9][j])
    save("pine" + str(i))
for i in range(12):
    start()
    w = 10 + i
    b(0, 0, 0, w, 9, 3, 14)
    for x in (0, w):
        b(x, 5, 4, x, 5, 12, 12)
    for x in range(w + 1):
        for j in range(6):
            b(
                x,
                j,
                8 + j,
                x,
                10 - j,
                8 + j,
                [17, 19, 20, 24][i % 4] if x // 3 % 2 else 23,
            )
    b(1, 0, 4, w - 1, 2, 4, 21)
    save("stall" + str(i))
for i in range(8):
    start()
    r = 2 + i % 3
    h = 4 + i
    b(0, 0, 0, r * 2, r * 2, h, 14)
    for z in (1, h - 1):
        b(0, 0, z, 2 * r, 2 * r, z, 12)
    save("cargo" + str(i))
start()
b(1, 1, 0, 2, 2, 13, 12)
b(0, 0, 12, 3, 3, 15, 21)
b(0, 0, 16, 3, 3, 16, 22)
save("lamp")

for i in range(7):
    start()
    h = [61, 70, 83, 95, 120, 135, 85][i]
    r = [15, 17, 18, 21, 27, 30, 18][i]
    for z in range(0, h, 10):
        disk(r + 3, r + 3, z, r, min(10, h - z), 7 if i != 6 or z // 10 % 2 else 17)
        for x in (-6, 0, 6):
            b(r + 3 + x, 3, z + 2, r + 4 + x, 6, z + 6, 22)
    disk(r + 3, r + 3, h, r + 3, 4, 6)
    if i == 6:
        disk(r + 3, r + 3, h + 4, r - 3, 13, 21)
        h += 13
    for j in range(r + 3):
        disk(r + 3, r + 3, h + 4 + j * 2, r + 3 - j, 2, 17 if i == 6 else 19)
    flag(r + 3, r + 3, h + 10 + r * 2)
    save("spire" + str(i))
for i in range(3):
    start()
    w = [140, 96, 220][i]
    b(0, 0, 0, w - 1, 10, 37, 6)
    for x in range(0, w - 4, 8):
        b(x, 0, 38, x + 4, 10, 43, 7)
    save("rampart" + str(i))
start()
for x in (0, 55):
    b(x, 0, 0, x + 22, 24, 53, 7)
b(0, 0, 30, 77, 24, 58, 6)
for x in range(23, 55, 4):
    b(x, 3, 20, x, 4, 30, 12)
for x in (5, 61):
    b(x, 0, 14, x + 10, 0, 48, 17)
    b(x + 4, 0, 18, x + 6, 0, 43, 21)
    b(x + 1, 0, 33, x + 9, 0, 36, 21)
for x in range(0, 75, 7):
    b(x, 0, 59, x + 3, 24, 65, 7)
save("gate")
start()
b(0, 0, 0, 43, 51, 3, 6)
b(2, 6, 4, 41, 50, 43, 16)
for x in range(3, 42, 7):
    b(x, 2, 4, x + 2, 6, 41, 7)
    b(x, 5, 23, x + 3, 6, 33, 22)
for j in range(22):
    b(j, 0, 42 + j, 43 - j, 51, 42 + j, 19)
disk(22, 24, 64, 6, 10, 7)
flag(22, 24, 74)
save("townHall")
for i in range(6):
    start()
    w = 80 + i * 6
    for j in range(12):
        for a in range(13 - j, 18 + j):
            cut = abs(a - 15) ** 2 // 11
            b(12 - j + cut // 3, a, j, w - 12 + j - cut, a, j, 13 if j % 4 else 15)
    for a in range(1, 30):
        cut = abs(a - 15) ** 2 // 11
        b(cut // 3, a, 12, w - 1 - cut, a, 12, 14)
        b(w - 2 - cut, a, 13, w - 1 - cut, a, 15, 12)
        b(cut // 3, a, 13, 13, a, 18, 13)
    for a in (1, 28):
        b(5, a, 13, w - 18, a, 15, 12)
        for u in range(8, w - 19, 6):
            b(u, a, 14, u + 2, a, 14, 21)
    b(w - 16, 14, 14, w + 10, 15, 15, 14)
    b(7, 6, 19, 9, 7, 28, 12)
    flag(8, 6, 29)
    for x in (w // 3, 2 * w // 3):
        b(x, 14, 12, x + 1, 15, 73, 12)
        b(x - 13, 11, 27, x + 13, 15, 28, 13)
        for z in range(28, 66):
            y = 12 - (z - 28) * (66 - z) // 64
            b(
                x - 12,
                y,
                z,
                x + 12,
                y,
                z,
                (
                    17
                    if z in (28, 29, 64, 65) or abs(z - 45) < 3 or (i % 2 and z % 9 < 2)
                    else 23
                ),
            )
        b(x - 14, 12, 66, x + 14, 15, 66, 13)
        flag(x, 14, 73)
    save("cog" + str(i))
start()
for j in range(32):
    b(0, j * 4, 4, 31, j * 4 + 3, 5, 13 + j % 2)
    if j % 4 == 0:
        for x in (1, 28):
            b(x, j * 4, 0, x + 2, j * 4 + 2, 3, 12)
save("jetty")
start()
disk(21, 21, 0, 21, 4, 7)
disk(21, 21, 4, 19, 1, 3)
disk(21, 21, 5, 3, 18, 6)
disk(21, 21, 23, 9, 2, 7)
disk(21, 21, 25, 2, 8, 4)
save("fountain")

for x in range(16):
    for y in range(16):
        put("tide" + str(rng.randrange(7)), 64 * x, 64 * y, 0)
nodes["town"] = dict(at=[128, 384, 1])
lots = []
stands = 0
for j in range(9):
    for i in range(12):
        if (i, j) in [(0, 0), (11, 0), (0, 8), (11, 8)]:
            continue
        castle = 4 <= i <= 7 and j >= 5
        market = 4 <= i <= 7 and 1 <= j <= 3
        group = f"ward{i}_{j}"
        nodes[group] = dict(parent="town", at=[64 * i, 64 * j, 0])
        tile = put(
            "block" + str(1 if castle or not j else 2 if market else 0), 0, 0, 0, group
        )
        if castle:
            continue
        put("lamp", 2, 2, 0, group, base=tile)
        put("lamp", 1, 54, 0, group, base=tile)
        if j == 4 and i in (5, 6):
            continue
        if j == 4 and i == 4:
            put("townHall", 10, 6, 0, group, base=tile)
            continue
        if market:
            if i == 5 and j == 2:
                put("fountain", 20, 10, 0, group, base=tile)
            if j != 2 or i in (4, 7):
                for x in (7, 35):
                    put("stall" + str(stands % 12), x, 21, 0, group, base=tile)
                    stands += 1
                    lots.append(tile)
            continue
        for x, y in [(6, 6), (35, 6), (6, 35), (35, 35)]:
            if j == 0 and y == 6:
                for k in range(3):
                    put(
                        "cargo" + str(rng.randrange(8)),
                        x + 9 * k,
                        y + rng.randrange(8),
                        0,
                        group,
                        base=tile,
                    )
            elif j >= 7 or rng.random() < 0.35:
                put("pine" + str(rng.randrange(16)), x + 3, y + 3, 0, group, base=tile)
            else:
                put(
                    "guildHouse" + str(len(lots) % 48),
                    x,
                    y,
                    0,
                    group,
                    rng.choice([0, 0, 1, 2, 3]),
                    tile,
                )
                lots.append(tile)

nodes["citadel"] = dict(parent="town", at=[256, 320, 6])
for k, x, y, t in [
    ("gate", 89, 8, 0),
    ("rampart0", 57, 236, 0),
    ("rampart0", 11, 56, 1),
    ("rampart0", 235, 56, 1),
    ("spire0", 4, 4, 0),
    ("spire1", 205, 4, 0),
    ("spire2", 4, 208, 0),
    ("spire3", 205, 205, 0),
    ("spire5", 93, 113, 0),
    ("spire4", 30, 105, 0),
    ("spire4", 164, 105, 0),
    ("spire2", 43, 8, 0),
    ("spire2", 164, 8, 0),
]:
    put(k, x, y, 0, "citadel", t)
for x in (208, 336, 496, 656, 784, 912):
    for y in (256, 384) if x == 912 else (256,):
        nodes[f"pier{x}_{y}"] = dict(template="dock", at=[x, y, 1])
for j in range(6):
    put("block1", 896, 512 + j * 64, 1)
put("spire6", 907, 524, 7)
for i, (x, y, t) in enumerate(
    [
        (105, 195, 0),
        (277, 236, 1),
        (370, 87, 0),
        (563, 201, 0),
        (719, 144, 2),
        (851, 232, 1),
    ]
):
    put("cog" + str(i), x, y, 1, t=t)
for x in range(384, 640, 64):
    put("block1", x, 960, 1)
for i in (1, 2):
    put("rampart" + str(i), 460 if i == 1 else 407, 780 if i == 1 else 970, 7)
dock = {"deck": dict(asset="jetty")}
for j in range(10):
    for dx in (2, 22):
        dock[f"load{dx}_{j}"] = dict(
            asset="cargo" + str(rng.randrange(8)),
            snap={
                "from": "foot",
                "target": "deck",
                "to": "top",
                "offset": [dx, j * 12, 0],
            },
        )
with open(sys.argv[1], "x", encoding="utf8") as f:
    json.dump(
        dict(
            size=[1024, 1024, 256],
            templates=dict(dock=dock),
            assets=assets,
            nodes=nodes,
            palette=palette,
        ),
        f,
    )
