"""Run with the optional vision environment. No network needed."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
from vision import infer, occlusion_audit, proposals

cube = {(x,y,z): 1 for x in range(5) for y in range(5) for z in range(2)}
labels = {p: ("base" if p[2] == 0 else "cap") for p in cube}
ends, inside, total = infer(cube, labels)
assert total == 18 and len(inside) == 18 and all(inside[p] == labels[p] for p in inside)
audit = occlusion_audit(ends, labels)
assert audit["hits"] == audit["predicted"] == audit["eligible"] > 0
for p in ((0,2,0), (4,2,0)):
    labels[p] = "other"
assert (2,2,0) not in infer(cube, labels)[1]
materials = {1: {"type": "diffuse", "rgb": [30, 60, 100]}}
for tag, model in proposals(cube, labels, ends, inside, materials, ["cap"]):
    assert model.keys() <= cube.keys()
    assert not tag.startswith("light")
print("masked voting, conflicting observations and palette guards passed")
