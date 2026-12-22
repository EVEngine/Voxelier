"""Use only Python's standard library for the CI wire and authoring tests."""
import base64
import json
from pathlib import Path
import subprocess
import sys
import tempfile

exe = Path(sys.argv[1]).resolve()
render = sys.argv[2].upper() in ("TRUE", "1", "ON", "YES")
samples = Path(__file__).resolve().parents[1] / "examples"


def run(*args):
    return subprocess.check_output([exe, *args], cwd=root, timeout=30)


def send(body):
    proc.stdin.write(json.dumps(body) + "\n")
    proc.stdin.flush()


def request(method, **params):
    send(dict(jsonrpc="2.0", id=1, method=method, params=params))
    reply = json.loads(proc.stdout.readline())
    assert reply["id"] == 1 and reply["jsonrpc"] == "2.0", reply
    return reply["result"]


def tool(name, fail=False, **kw):
    result = request("tools/call", name="voxelier_" + name, arguments=kw)
    assert result["isError"] == fail, result
    if fail:
        return
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    return result["structuredContent"]


def check():
    proc.stdin.write("{\n")
    proc.stdin.flush()
    assert json.loads(proc.stdout.readline())["error"]["code"] == -32700
    hello = request("initialize", protocolVersion="2025-06-18")
    assert hello["protocolVersion"] == "2025-06-18"
    version = subprocess.check_output([exe, "--version"], text=True).strip()
    assert version == "Voxelier " + hello["serverInfo"]["version"]
    send(dict(jsonrpc="2.0", method="notifications/initialized"))
    assert request("ping") == {}
    listing = request("tools/list")["tools"]
    assert len(listing) == 29 + 4 * render
    assert {"tools", "resources", "prompts"} <= hello["capabilities"].keys()
    assert request("resources/templates/list") == {"resourceTemplates":[]}
    for item in request("resources/list")["resources"]:
        value = json.loads(request("resources/read", uri=item["uri"])["contents"][0]["text"])
        assert value == tool("catalog" if item["uri"].endswith("catalog") else "doctor")
    assert request("prompts/list")["prompts"][0]["name"] == "review_voxel"
    text = request("prompts/get", name="review_voxel", arguments={"source":"asset.vox"})["messages"][0]["content"]["text"]
    assert "asset.vox" in text and ("voxelier_preview" in text) == render
    for method, args, code in (("resources/read", {"uri":"file:///secret"}, -32002),
                              ("prompts/get", {"name":"review_voxel","arguments":{"source":"../a.vox"}}, -32602)):
        send(dict(jsonrpc="2.0", id=3, method=method, params=args))
        assert json.loads(proc.stdout.readline())["error"]["code"] == code
    assert json.loads(run("tools")) == listing
    assert json.loads(run("tools","pack")) == next(t for t in listing if t["name"]=="voxelier_pack")
    assert tool("doctor") == json.loads(run("doctor"))
    assert tool("doctor")["renderer"] == render and tool("doctor")["toolCount"] == len(listing)
    assert tool("files")["files"] == []
    invalid = request("tools/call", name="voxelier_extract", arguments={"source":"models.vox"})
    assert invalid["isError"] and "index" in invalid["structuredContent"]["required"]
    assert "hint" in invalid["structuredContent"]
    scene = tool("catalog")["example"]
    scene["layers"].append(dict(name="off", visible=False))
    scene["instances"]["clone"] = dict(part="block", at=[24, 20, 0], layer="props")
    scene["instances"]["hidden"] = dict(part="block", at=[0, 0, 20], layer="off")
    first = tool("create", scene=scene, output="a.json")
    before = (root / "a.json").read_bytes()
    tool("create", scene=scene, output="a.json", fail=True)
    assert tool("inspect", source="a.json")["scene"] == scene
    assert tool("analyze", source="a.json")["floating"] == 0
    local = dict(instances=dict(b=dict(edits=[["select", 0, 0, 0, 0, 3, 2], ["clear"]],
                                       turns=1, at=[0, 16, 10])))
    second = tool("patch", source="a.json", output="b.json", patch=local)
    assert second["voxels"] == first["voxels"] - 12
    assert second["instances"]["b"]["bounds"] == [[0, 16, 10], [3, 18, 12]]
    assert second["instances"]["clone"] == first["instances"]["clone"]
    shared = dict(parts=dict(block=dict(edits=[["box", 0, 0, 0, 1, 1, 0, 3]])))
    third = tool("patch", source="b.json", output="c.json", patch=shared)
    assert third["instances"]["clone"]["voxels"] == 4 and third["instances"]["b"]["voxels"] == 2
    assert (root / "a.json").read_bytes() == before
    conflict = dict(instances=dict(clone=dict(at=[15, 15, 0])))
    stats = tool("patch", source="a.json", output="collision.json", patch=conflict)
    assert stats["collisions"] == {"b": {"clone": 48}} and stats["overwrites"] == 48
    unhide = dict(layers=[dict(name="props"), dict(name="off")])
    tool("patch", source="a.json", output="visible.json", patch=unhide)
    assert tool("analyze", source="visible.json")["floating"] == 1
    args = root / "args.json"
    args.write_text(json.dumps({"source": "a.json"}))
    assert json.loads(run("call", "voxelier_inspect", args))["scene"] == scene
    for path in ["../a.json", "C:/a.json", "con.json", "a.nut", "a.json:stream"]:
        tool("inspect", source=path, fail=True)
    for bad in [dict(size=[1, 1, 1]), dict(parts=dict(oak=None)), dict(parts=dict(oak=dict(generator="tree();"))),
                dict(size=[True, 2, 4]), dict(parts=dict(oak=dict(args=[99]))), dict(layers=[])]:
        tool("patch", source="a.json", output="bad.json", patch=bad, fail=True)
        assert not (root / "bad.json").exists()
    tool("export", source="a.json", output="a.vox")
    graph = tool("graph", source="a.json", output="graph.vox")
    assert graph["version"] == 200 and graph["models"] >= 1 and graph["metadataChunks"] >= 3
    run("scene", "a.json", "again.vox")
    assert tool("pack",sources=["a.vox","again.vox"],output="pair.vox")["models"] == 2
    assert [m["index"] for m in tool("models",source="pair.vox")["models"]] == [0,1]
    tool("extract",source="pair.vox",index=1,output="picked.vox")
    assert (root/"picked.vox").read_bytes() == (root/"a.vox").read_bytes()
    (root/"ignore.exe").write_bytes(b"")
    files = tool("files")
    assert "picked.vox" in files["files"] and "ignore.exe" not in files["files"]
    assert not files["truncated"]
    for inputs in (["a.vox"], ["../a.vox","again.vox"], ["a.vox","a.json"]):
        tool("pack", sources=inputs,output="blocked.vox",fail=True)
    tool("extract",source="pair.vox",index=2,output="blocked.vox",fail=True)
    assert not (root/"blocked.vox").exists()
    assert (root / "a.vox").read_bytes() == (root / "again.vox").read_bytes()
    issue = dict(parts=dict(dot=dict(generator="custom", edits=[["box", 0, 0, 0, 0, 0, 0, 2]])),
                 instances=dict(dot=dict(part="dot", layer="props", at=[5, 16, 10])))
    tool("patch", source="b.json", output="issue.json", patch=issue)
    report = tool("analyze", source="issue.json")
    assert report["singletons"] == 1 and report["floating"] == 2
    assert any(d["instances"] == ["dot"] for d in report["details"])
    assert tool("repair", source="issue.json", output="fixed.vox", max_size=1)["removedVoxels"] == 1
    assert json.loads(run("analyze", "fixed.vox"))["floating"] == 1
    if render:
        result = request("tools/call", name="voxelier_preview", arguments=dict(source="a.json", view="iso"))
        assert not result["isError"],result
        assert base64.b64decode(result["content"][1]["data"]).startswith(b"\x89PNG\r\n\x1a\n")
    run("build", samples / "courtyard.nut", "courtyard.vox")
    for scene in ("garden", "village"):
        info = json.loads(run("scene", samples / "scenes" / (scene + ".json"), scene + ".vox"))
        assert info["overwrites"] == 0, info.get("collisions")
        report = tool("analyze", source=scene + ".vox")
        assert report["floating"] == 0 and report["components"] == 1


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    with subprocess.Popen([exe, "mcp", "--root", tmp], text=True, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, encoding="utf8") as proc:
        try:
            check()
        finally:
            proc.stdin.close()
            assert proc.wait(timeout=10) == 0
