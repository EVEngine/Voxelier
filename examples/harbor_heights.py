"""Add a ridge, two terraces and building approaches east of Saltwind."""

from pathlib import Path
import json, sys

doc = json.loads(Path(sys.argv[1]).read_bytes())
doc["size"][0] = 1280
nodes = doc["nodes"]
assets = doc["assets"]


def place(key, at, size, boxes):
    assets[key] = dict(size=size, boxes=boxes)
    nodes[key] = dict(asset=key, at=at)


place(
    "foothills",
    [960, 448, 1],
    [256, 256, 6],
    [[0, 0, 0, 255, 255, 4, 5], [0, 0, 5, 255, 255, 5, 9]],
)
for tag, y in (("north", 672), ("south", 448)):
    length = 32 if tag == "north" else 64
    place(
        tag,
        [1080, y, 7],
        [112, length, 12],
        [[0, 0, 0, 111, length - 1, 10, 6], [0, 0, 11, 111, length - 1, 11, 9]],
    )
# Terraced foothills with a gradual northern incline and a steep southern bank.
for name, x, y, width, stride in (
    ("slope", 1080, 584, 40, 2),
    ("bank", 1152, 512, 40, 4),
):
    rows = []
    for section in range(12 // stride):
        for i in range(16):
            ground = 12 - section * stride - round(stride * min(i, 7) / 7)
            j = section * 16 + i
            j = 87 - j if name == "slope" else j
            if ground > 0 and j >= 0:
                rows.append(
                    [0, j, 0, width - 1, j, ground - 1, 9 if section % 2 else 10]
                )
    place(name, [x, y, 7], [width, max(b[4] for b in rows) + 1, 12], rows)
place(
    "ridge",
    [1008, 512, 7],
    [40, 104, 36],
    [
        [0, 0, 0, 39, 103, 18, 6],
        [0, 0, 19, 39, 103, 19, 9],
        [4, 6, 20, 34, 95, 27, 5],
        [4, 6, 28, 34, 95, 28, 10],
        [10, 13, 29, 29, 88, 34, 6],
        [10, 13, 35, 29, 88, 35, 9],
    ],
)
for i, (x, y, z) in enumerate(
    [
        (1019, 538, 43),
        (1019, 580, 43),
        (1060, 593, 7),
        (1070, 518, 7),
        (982, 532, 7),
        (1060, 620, 7),
        (1182, 625, 7),
        (1062, 472, 7),
        (982, 606, 7),
    ]
):
    nodes["fir" + str(i)] = dict(asset="pine" + str(i + 6), at=[x, y, z])
entrances = {"quay": [956, 564, 7], "lower": [1124, 564, 7]}
for i, (x, y) in enumerate(
    [
        (972, 463),
        (1008, 482),
        (1042, 461),
        (1194, 478),
        (1194, 596),
        (1165, 625),
        (1148, 644),
        (1000, 643),
        (1026, 658),
        (970, 676),
        (990, 517),
    ]
):
    nodes["wood" + str(i)] = dict(asset="pine" + str(i + 1), at=[x, y, 7])
for label, x, y, z, turns in [
    ("eastGate", 1188, 564, 7, 3),
    ("chapel", 1124, 508, 19, 2),
    ("inn", 1164, 508, 19, 2),
    ("keep", 1124, 676, 19, 0),
    ("mill", 1092, 676, 19, 0),
]:
    assets["guildHouse0"]["anchors"]["door"] = [9, -4, 0]
    dx, dy = [(9, -4), (4, 9), (-9, 4), (-4, -9)][turns]
    nodes[label] = dict(asset="guildHouse0", at=[x - dx, y - dy, z], turns=turns)
    entrances[label] = dict(target=label, anchor="door")


def link(a, b, mode="road"):
    return {"from": a, "to": b, "mode": mode}


request = dict(
    key="heights",
    pitch=8,
    clearance=7,
    entrances=entrances,
    terrain=dict(
        ground=["foothills", "north", "south", "block1", "slope", "bank"],
        excavate=["ridge"],
    ),
    colors=dict(main=7, border=5, ramp=15, stairs=14, tunnel=8, deck=8, post=6),
    links=[
        link("quay", "lower"),
        link("lower", "eastGate"),
        link("chapel", "keep"),
        link("keep", "mill"),
        link("chapel", "inn"),
        link("inn", "eastGate", "foot"),
        link("mill", "lower"),
    ],
)
for path, data in zip(sys.argv[2:4], (doc, request)):
    with open(path, "x", encoding="utf8") as f:
        json.dump(data, f)
