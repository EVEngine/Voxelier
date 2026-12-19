"""Small deterministic boundary and concurrent version regression suite."""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import world
from atlas_stream import Stream, audit
from revisions import publish, inspect


def run(root, cli):
    def cube(width):
        return dict(size=[width, 1, 1], boxes=[[0, 0, 0, width - 1, 0, 0, 1]])

    assets = {kind: cube(1) for kind in ("river", "terrain", "marker")}
    assets["road"] = cube(2)
    nodes = dict(
        roadA=dict(asset="road", at=[126, 1, 0]),
        roadB=dict(asset="road", at=[128, 1, 0]),
        openRoad=dict(asset="road", at=[126, 9, 0]),
        west=dict(asset="marker", at=[10, 3, 0]),
        east=dict(asset="marker", at=[210, 3, 0]),
    )
    for i, kind in enumerate(("river", "terrain")):
        for x in (127, 128):
            nodes[kind + str(x)] = dict(asset=kind, at=[x, i + 4, 0])
    doc = dict(assets=assets, nodes=nodes, size=[256, 128, 16], palette=["89abcd"])
    base = root / "base"
    world.assemble(cli, root, doc, base, partition=dict(tags={"river": "water"}))
    assert audit(base)["contacts"] == {"road": 1, "terrain": 1, "river": 1}
    stream = Stream(base, 1)
    stats = stream.follow(["0_0", "0_0", "1_0"])
    assert stats["hits"] == 1 and stats["evicted"] == 1 and stats["resident"] == ["1_0"]
    try:
        Stream(base, 1, 1).load("0_0")
        raise AssertionError("budget not enforced")
    except ValueError as e:
        assert "budget" in str(e)

    def edit(name, key, x, y=3):
        return publish(
            root,
            cli,
            "base",
            name,
            dict(
                action="edit",
                patch=dict(
                    area=[0, 0, 256, 128], put={key: dict(asset="marker", at=[x, y, 0])}
                ),
            ),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda a: edit(*a), [("west1", "west", 18), ("east1", "east", 204)]
            )
        )
    assert [r["atlas"]["indexChanged"] for r in results] == [["0_0"], ["1_0"]]

    def combine(key, right):
        return publish(
            root, cli, "base", key, dict(action="merge", left="west1", right=right)
        )

    assert combine("both", "east1")["published"]
    assert set(inspect(root, "both", dict(action="history"))["versions"]) == {
        "base",
        "west1",
        "east1",
        "both",
    }
    assert inspect(root, "both", dict(action="diff", against="base"))["changed"][
        "nodes"
    ] == ["east", "west"]
    assert publish(root, cli, "both", "undo", dict(action="restore", version="base"))[
        "published"
    ]
    assert (root / "undo" / "scene.json").read_bytes() == (
        base / "scene.json"
    ).read_bytes()
    edit("alt", "west", 22)
    edit("overlap", "east", 18)
    assert combine("conflict", "alt")["conflicts"] == ["nodes.west"]
    assert not combine("collision", "overlap")["published"]
    assert not (root / "conflict").exists() and not (root / "collision").exists()
    # Adjacent blocker removes a candidate on a different page.
    blocked = edit("blocked", "extra", 128, 9)
    assert blocked["atlas"]["changed"] == ["1_0"]
    assert blocked["atlas"]["indexChanged"] == ["0_0", "1_0"]
    for key in ("roadB", "terrain128", "river128"):
        response = publish(
            root,
            cli,
            "base",
            "broken",
            dict(action="edit", patch=dict(area=[128, 0, 128, 128], remove=[key])),
        )
        assert (
            not response["published"]
            and response["conflicts"][0]["seams"]
            and not (root / "broken").exists()
        )
    file = base / "regions" / "0_0" / "0.vox"
    file.write_bytes(b"bad")
    try:
        Stream(base).load("0_0")
        raise AssertionError("corrupt page accepted")
    except ValueError as e:
        assert "integrity" in str(e)
    print(
        "Streaming, incremental indices, merge, restore, conflicts and three broken seams passed"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), Path(sys.argv[1]).resolve())
