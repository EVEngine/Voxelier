"""Prepare Saltwind routing modules, obstacles and endpoint-only route requests."""

import json
from pathlib import Path
import sys

scene = json.loads(Path(sys.argv[1]).read_bytes())
assets = scene["assets"]
requests = []


def obstacle(name, at, size, boxes):
    assets[name] = dict(size=size, boxes=boxes)
    scene["nodes"][name] = dict(asset=name, at=at)


obstacle(
    "reef",
    [416, 304, 1],
    [32, 32, 19],
    [
        [0, 2, 0, 31, 29, 5, 5],
        [4, 0, 4, 23, 31, 9, 6],
        [7, 6, 10, 19, 26, 16, 5],
        [8, 10, 17, 17, 24, 18, 7],
    ],
)
obstacle(
    "watch",
    [496, 988, 7],
    [24, 24, 60],
    [
        [0, 0, 0, 23, 23, 42, 6],
        [2, 2, 43, 21, 21, 47, 19],
        [5, 5, 48, 18, 18, 52, 19],
        [8, 8, 53, 15, 15, 59, 21],
    ],
)


def route(kind, n, start, end):
    half = n // 2
    z = 4 if kind == "bridge" else 0
    modules = []
    for face, suffix in [(0, "Run"), (1, "Left"), (3, "Right")]:
        key = kind + suffix
        modules.append(key)
        boxes = []

        def box(x, y, h, X, Y, H, color):
            boxes.append([x, y, h, X, Y, H, color])

        # Local geometry enters from the west, leaves east, north or south.
        def strip(width, h, H, color):
            a, b = half - width, half + width - 1
            box(0, a, h, n - 1 if face == 0 else b, b, H, color)
            if face:
                box(a, a if face == 1 else 0, h, b, n - 1 if face == 1 else b, H, color)

        if kind == "road":
            strip(4, 0, 0, 5)
            strip(3, 0, 0, 6)
            strip(1, 0, 0, 7)
        elif kind == "wall":
            strip(3, 0, 25, 6)
            strip(4, 25, 26, 7)
            for x in (0, 5):
                for y in (0, 5):
                    box(x, y, 27, x + 2, y + 2, 30, 6)
        else:
            strip(8, 4, 5, 13)
            strip(6, 5, 5, 14)
            for x in (1, 12):
                for y in (1, 12):
                    box(x, y, 0, x + 2, y + 2, 9, 12)
                    box(x, y, 10, x + 2, y + 2, 11, 21)
            for edge in (0, 15):
                if (face, edge) not in ((1, 15), (3, 0)):
                    box(0, edge, 6, 15, edge, 7, 13)
            if face:
                box(15, 0, 6, 15, 15, 7, 13)
        anchors = dict(
            entry=[0, half, z],
            exit={0: [n, half, z], 1: [half, n, z], 3: [half, 0, z]}[face],
        )
        ports = dict(
            entry=dict(kind=kind, face=2, role="in"),
            exit=dict(kind=kind, face=face, role="out"),
        )
        assets[key] = dict(
            size=[n, n, max(b[5] for b in boxes) + 1],
            anchors=anchors,
            ports=ports,
            boxes=boxes,
        )
    requests.append(
        dict(
            key=kind,
            kind=kind,
            pitch=n,
            modules=modules,
            start=start,
            end=end,
            startFace=0,
            endFace=0,
        )
    )


route("road", 8, [396, 550, 7], [628, 550, 7])
route("wall", 8, [396, 1000, 7], [628, 1000, 7])
route("bridge", 16, [376, 320, 1], [488, 320, 1])
for path, data in zip(sys.argv[2:4], (scene, requests)):
    with open(path, "x", encoding="utf8") as f:
        json.dump(data, f)
