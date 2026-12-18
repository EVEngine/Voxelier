"""GPU smoke test. Pass a Saltwind workspace as the second argument for the tour."""

import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from world_formats import vox_scene


def fixture(root, name, color):
    folder = root / name
    region = folder / "regions" / "0_0"
    region.mkdir(parents=True)
    size = [128, 128, 64]
    data = vox_scene(
        {
            "block": dict(
                size=[8] * 3,
                xyz=bytes(
                    v for i in range(512) for v in (i % 8, i // 8 % 8, i // 64, 1)
                ),
                palette=bytes(color),
                materials={},
            )
        },
        {"box": dict(asset="block", turns=0, at=[60, 60, 0])},
        size,
    )
    (region / "0.vox").write_bytes(data)
    (folder / "atlas.json").write_text(
        json.dumps(
            dict(
                size=size,
                regions={
                    "0_0": dict(
                        origin=[0] * 3,
                        pages=[dict(sha256=hashlib.sha256(data).hexdigest())],
                    )
                },
            )
        )
    )


def run(root, real):
    out = root / "HarborLive"
    with subprocess.Popen(
        [sys.argv[1], root, out],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:

        def frame(name, **camera):
            for i in range(100):
                print(json.dumps(camera), file=proc.stdin, flush=True)
                record = json.loads(proc.stdout.readline())
                assert "error" not in record, record
                assert (
                    record["cpuBytes"] <= record["cpuLimit"]
                    and record["gpuBytes"] <= record["gpuLimit"]
                )
                if not record["pending"]:
                    break
            else:
                raise AssertionError(record)
            data = (out / "frame.png").read_bytes()
            (out / (name + ".png")).write_bytes(data)
            (out / (name + ".json")).write_text(json.dumps(record, indent=2))
            print(
                name,
                len(record["visible"]),
                len(record["prefetch"]),
                record["gpuHits"],
                record["uploads"],
                record["limited"],
                i,
                flush=True,
            )
            return record, data

        if not real:
            cam = dict(eye=[64, 30, 18], target=[64, 64, 4])
            _, before = frame("red", atlas="Red", **cam)
            r, after = frame("blue", atlas="Blue", **cam)
            assert before != after and r["changed"] == ["0_0"]
            (root / "Red/regions/0_0/0.vox").write_bytes(b"invalid")
            print(json.dumps(dict(cam, atlas="Red")), file=proc.stdin, flush=True)
            assert "error" in json.loads(proc.stdout.readline())
            assert after == (out / "frame.png").read_bytes()
            return
        cam = {
            "atlas": "Union",
            "eye": [1140, 729, 120],
            "target": [1100, 857, 6],
            "radius": 295,
            "detail": 85,
            "fov": 46,
        }
        first, png = frame("origin", **dict(cam, atlas="Origin"))
        assert set(first["lod"].values()) == {0, 1, 2} and first["culled"]
        hit, again = frame("cached", **dict(cam, atlas="Origin"))
        assert hit["uploads"] == 0 and png == again
        r, _ = frame("citadel", **cam)
        assert set(r["changed"]) == {"8_7", "9_6"} and r["uploads"] == 2
        v = [-360, -210, 0]
        cam.update(radius=170)
        a, _ = frame("predict", **cam, velocity=v, lookahead=1)
        for key in ["eye", "target"]:
            cam[key] = [x + y for x, y in zip(cam[key], v)]
        b, _ = frame("arrival", **cam)
        assert (
            a["prefetch"]
            and set(a["prefetch"]) <= set(b["visible"])
            and b["gpuHits"] >= len(a["prefetch"])
            and b["evicted"]
            and b["unloaded"]
        )
        low, _ = frame("limited", **cam, cpuBytes=160000, gpuBytes=90000, settle=False)
        assert low["limited"]
        port, _ = frame(
            "oldport",
            atlas="Union",
            eye=[670, 200, 385],
            target=[518, 535, 9],
            radius=470,
            detail=210,
            settle=False,
        )
        assert port["visible"]
        all_tiles, _ = frame(
            "overview",
            atlas="Union",
            eye=[800, -580, 1060],
            target=[640, 632, 0],
            radius=1200,
            detail=240,
            fov=56,
        )
        assert len(all_tiles["visible"]) == 89


def watch(root):
    out = root / "watch"
    out.mkdir()
    camera = out / "camera.json"
    camera.write_text(
        json.dumps(dict(atlas="Red", eye=[64, 30, 18], target=[64, 64, 4]))
    )

    def wait(n):
        for _ in range(120):
            path = out / "frame.json"
            if path.exists() and json.loads(path.read_bytes())["frame"] == n:
                return (out / "frame.png").read_bytes()
            time.sleep(0.1)
        raise AssertionError("watch timed out")

    with subprocess.Popen(
        [sys.argv[1], root, out, "--watch"], stdout=subprocess.DEVNULL
    ) as p:
        try:
            before = wait(1)
            for file in ["regions/0_0/0.vox", "atlas.json"]:
                (root / "Red" / file).write_bytes((root / "Blue" / file).read_bytes())
            assert wait(2) != before
            camera.write_text('{"stop":true}')
            assert p.wait(timeout=5) == 0
        finally:
            if p.poll() is None:
                p.kill()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    fixture(root, "Red", [250, 30, 15, 255])
    fixture(root, "Blue", [10, 30, 255, 255])
    watch(root)
    (root / "Red").rename(root / "Updated")
    fixture(root, "Red", [250, 30, 15, 255])
    run(root, False)
if len(sys.argv) > 2:
    run(Path(sys.argv[2]), True)
