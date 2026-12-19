"""Add typed ports to a harbor brief and produce a separate stitch request."""

import json
import sys
from pathlib import Path

scene = json.loads(Path(sys.argv[1]).read_bytes())
assets = scene["assets"]


def port(a, name, kind, face, point, role="out"):
    assets[a]["anchors"][name] = point
    assets[a].setdefault("ports", {})[name] = dict(kind=kind, face=face, role=role)


port("jetty", "sea", "dock", 3, [16, 0, 4])
deck = [[i, 0, 4, i + 3, 15, 5, 13 + i // 4 % 2] for i in range(0, 32, 4)]
for i in (2, 27):
    for j in (1, 12):
        deck.extend([[i, j, 0, i + 2, j + 2, 9, 12], [i, j, 10, i + 2, j + 2, 11, 21]])
assets["walk"] = dict(size=[32, 16, 12], boxes=deck, anchors={})
port("walk", "start", "dock", 2, [0, 8, 4], "in")
port("walk", "end", "dock", 0, [32, 8, 4])
port("walk", "left", "dock", 1, [16, 16, 4])
port("walk", "right", "dock", 3, [16, 0, 4])

port("rampart2", "west", "wall", 2, [0, 5, 0])
port("rampart2", "east", "wall", 0, [220, 5, 0])
assets["wallEnd"] = dict(
    size=[12, 11, 44],
    boxes=[
        [0, 0, 0, 11, 10, 37, 6],
        [0, 0, 38, 4, 10, 43, 7],
        [8, 0, 38, 11, 10, 43, 7],
    ],
    anchors={},
)
port("wallEnd", "start", "wall", 2, [0, 5, 0], "in")
steps = []
for x in (208, 336, 496, 784, 912):
    name = f"walk{x}"
    steps.append(dict(key=name, asset="walk", near=[x + 16, 256, 5]))
    for side in ("left", "right", "end"):
        steps.append(dict(key=name + side, asset="walk", target=name, to=side))
for x in (407, 627):
    steps.append(dict(key=f"wall{x}", asset="wallEnd", near=[x, 975, 7]))
for path, data in zip(sys.argv[2:4], (scene, steps)):
    with open(path, "x", encoding="utf8") as f:
        json.dump(data, f)
