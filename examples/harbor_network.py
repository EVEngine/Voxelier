"""Declare Saltwind entrances and regional links without waypoints."""

import json
import sys
from pathlib import Path

scene = json.loads(Path(sys.argv[1]).read_bytes())
assets = scene["assets"]
entrances = dict(
    west=[398, 586, 7], east=[626, 586, 7], westPier=[350, 318, 7], harbor=[510, 318, 7]
)
for name, node in scene["nodes"].items():
    key = node.get("asset")
    if key in ("gate", "townHall"):
        assets[key]["anchors"]["door"] = [41, -2, 0] if key == "gate" else [20, -4, 0]
        entrances[key] = dict(target=name, anchor="door")
    if (
        key
        and key.startswith("stall")
        and node["parent"] in ("ward4_1", "ward6_1", "ward7_2", "ward5_3", "ward7_3")
    ):
        assets[key]["anchors"]["counter"] = [7, -3, 0]
        entrances[name] = dict(target=name, anchor="counter")
request = dict(
    key="salt",
    pitch=4,
    entrances=entrances,
    links=[["gate", "harbor"], ["west", "east"], ["westPier", "harbor"]],
    water=[key for key in assets if key.startswith("tide")],
    colors=dict(main=7, branch=14, border=5, junction=15, deck=14, post=12),
)
for path, data in zip(sys.argv[2:4], (scene, request)):
    with open(path, "x", encoding="utf8") as f:
        json.dump(data, f)
