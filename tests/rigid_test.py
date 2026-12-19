"""Exercise native Jolt without requiring a GPU."""

from itertools import product
import json
import subprocess
import sys


def cube(z):
    return dict(
        center=[0, 0, z],
        points=list(product((-2, 2), repeat=3)),
        velocity=[0, 0, 0],
        spin=[0, 0, 0],
        mass=10,
        friction=0.65,
        bounce=0.05,
    )


def run(*objects):
    payload = dict(terrain=[[[0, 0, -0.5], [120, 120, 1]]], bodies=objects)
    data = subprocess.check_output(
        [sys.argv[1]], input=json.dumps(payload).encode(), timeout=30
    )
    return json.loads(data)


delayed = run(dict(cube(10), releaseTick=24))
assert all(
    abs(f["poses"][0][2] - 10) < 0.001 for f in delayed["frames"] if f["tick"] <= 24
)
assert abs(delayed["frames"][-1]["poses"][0][2] - 2) < 0.15
stack = run(cube(6), cube(15))
assert stack["dynamicContacts"] and stack["backend"] == "Jolt"
assert stack["ticks"] == stack["frames"][-1]["tick"]
a, b = stack["frames"][-1]["poses"]
assert abs(a[2] - 2) < 0.15 and abs(b[2] - 6) < 0.2, (a, b)
sliding = cube(2)
sliding["velocity"] = [10, 0, 0]
sliding["friction"] = 0.12
slick = run(sliding)
sliding["friction"] = 1
rough = run(sliding)
assert slick["horizontalTravel"][0] > rough["horizontalTravel"][0] > 0.1
print(
    "Slip distance on low and high friction",
    slick["horizontalTravel"],
    rough["horizontalTravel"],
)
rolling = cube(12)
rolling["spin"] = [5, 0, 1]
assert run(rolling)["rotation"][0] > 2


# A falling cube strikes an initially held cube. Only the weak one releases.
def impact(limit):
    payload = dict(
        feedback=True,
        terrain=[[[0, 0, -0.5], [120, 120, 1]]],
        bodies=[cube(14), dict(cube(6), held=True, impactLimit=limit)],
    )
    reply = [dict(index=1, tick=100, velocity=[0, 0, 0])]
    data = subprocess.check_output(
        [sys.argv[1]],
        input=(json.dumps(payload) + "\n" + json.dumps(reply) + "\n").encode(),
        timeout=30,
    )
    return [json.loads(line) for line in data.splitlines()]


event, weak = impact(1)
(strong,) = impact(10000)
hit = event["hits"][0]
assert 0 < event["tick"] < 100 and (hit["source"], hit["target"]) == (0, 1)
assert hit["impulse"] > 1 and strong["peakImpulses"][1] >= 1
assert abs(strong["frames"][-1]["poses"][1][2] - 6) < 0.01
assert abs(weak["frames"][-1]["poses"][1][2] - 2) < 0.2
