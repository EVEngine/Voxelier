"""Optional external MCP SDK smoke test. Install mcp>=1.20,<2 first."""
import asyncio
import base64
import json
import sys
import tempfile
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def verify(client, root):
    await client.initialize()
    names = {x.name for x in (await client.list_tools()).tools}
    print(sorted(names))

    async def call(name, **kwargs):
        result = await client.call_tool("voxelier_" + name, kwargs)
        assert not result.isError, result
        return result.structuredContent

    samples = Path(__file__).resolve().parents[1] / "examples" / "scenes"
    (root/"plant.png").write_bytes((samples.parents[1]/"benchmark/v1/sprout.png").read_bytes())
    created = await call("author", source="plant.png", output="plant.vox", category="plant", edge=48)
    fitted = await call("iterate", source="plant.png", output="fitted.vox", category="plant", edge=48, steps=4)
    assert fitted["feedback"]["after"]["rgbMAE"] < fitted["feedback"]["before"]["rgbMAE"]
    leaves = await call("part", source="plant.vox", output="leaves.vox", category="plant", label="leaves")
    assert leaves["voxels"] == created["parts"]["leaves"] > 0
    for name in ("village.json", "garden.json"):
        await call("create", scene=json.loads((samples / name).read_text()), output=name)
    for qa in ET.parse(Path(__file__).with_name("evaluation.xml")).getroot():
        field = qa.get("field")
        tool = "analyze" if field in ("floating", "components") else "inspect"
        actual = await call(tool, source=qa.get("scene") + ".json")
        for key in field.split("."):
            actual = actual[key]
        if field == "instances":
            actual = len(actual)
        assert actual == json.loads(qa.findtext("answer")), (field, actual)
    print("10 evaluation checks passed")
    patch = {"instances": {"inn": {"remap": {"5": 9, "6": 10}}}}
    await call("patch", source="village.json", output="spring.json", patch=patch)
    for filename, expected in (("village.json", 8), ("spring.json", 9)):
        data = await call("inspect", source=filename)
        assert data["scene"]["instances"]["inn"]["remap"]["5"] == expected
    await call("export", source="spring.json", output="spring.vox")
    assert (await call("analyze", source="spring.vox"))["floating"] == 0
    (root/'gem.obj').write_bytes((samples.parent/'gem.obj').read_bytes())
    clip = json.loads((samples.parent/'walk.json').read_text())
    assert (await call("animate",clip=clip,output="walk.vox"))["frames"] == 8
    mesh = await call("voxelize",source="gem.obj",output="gem.vox",resolution=32,fill="solid")
    program = {"palette":[["ramp",2,6,0x148288,0xc6f7fb]],"edits":[["texture",2,6,9,62]]}
    stats = await call("process",source="gem.vox",program=program,output="jade.vox")
    assert stats["voxels"] == mesh["voxels"]
    asset = await call("game",source="jade.vox",output="jade.glb",lod=1,rig=[])
    assert asset["triangles"]==asset["quads"]*2 and (root/"jade.glb").read_bytes()[:4]==b"glTF"
    print("Greedy GLB export via MCP passed")
    exe = Path(sys.argv[1]).resolve()
    for asset in ("scout", "moth"):
        subprocess.check_output([exe, "build", samples.parent/(asset+".nut"), root/(asset+".vox")])
    plan = {"size":[9,7,16],"views":{}}
    for axis in ("front","back","right","left","top","bottom"):
        for channel in ("color","depth"):
            name = axis+channel+".png"
            response = await client.call_tool("voxelier_project",dict(source="scout.vox",output=name,axis=axis,channel=channel))
            assert base64.b64decode(response.content[1].data)==(root/name).read_bytes()
        plan["views"][axis]={"image":axis+"color.png"}
    await call("cutout",source="frontcolor.png",output="clean.png",tolerance=20)
    await call("reconstruct",plan=plan,output="hull.vox")
    for axis, view in plan["views"].items():
        view["depth"]=axis+"depth.png"
    diff = await call("compare",source="hull.vox",plan=plan)
    assert diff["agreement"] < 1 and "errorPixels" in diff["views"]["front"]
    fixed = await call("correct",source="hull.vox",plan=plan,output="fixed.vox")
    assert fixed["removed"]==19 and fixed["after"]["agreement"]==1
    print("MCP projection, cutout, reconstruction, comparison and correction passed")
    rig = await call("autorig",source="scout.vox",output="auto.json")
    assert len(rig["rig"]) == 6
    await call("game",source="scout.vox",output="actor.glb",rig=rig["rig"],lod=0)
    assert (await call("score",source="moth.vox"))["symmetryX"] == 1
    await call("style",source="moth.vox",style="forest",output="forest.vox")
    if "voxelier_preview" in names:
        subprocess.check_output([exe,"sprite",root/"moth.vox",root/"ref.png","front","128"])
        await call("reference",source="ref.png",mode="round",resolution=48,depth=9,colors=12,output="volume.vox")
        feedback = await call("refine",source="volume.vox",view="iso",steps=2,output="best.vox")
        assert feedback["after"]["score"] >= feedback["before"]["score"]
        print("Reference, styles, rig, scoring and feedback passed")
        await call("sheet",clip=clip,output="walk.png",view="iso",columns=4,size=96)
        await call("render",source="jade.vox",output="jade.png",view="iso",light={"fog":0.006,"warmth":0.5})
        assert all((root/name).read_bytes().startswith(b"\x89PNG") for name in ["jade.png","walk.png"])
        print("Mesh, procedural texture, animation, lighting and transparent sheet passed")
        result = await client.call_tool("voxelier_preview", {"source": "spring.vox", "view": "three-quarter"})
        png = base64.b64decode(result.content[1].data)
        assert png.startswith(b"\x89PNG") and len(png) > 4096
        print("PNG bytes", len(png))


async def main():
    with tempfile.TemporaryDirectory() as root:
        server = StdioServerParameters(command=str(Path(sys.argv[1]).resolve()), args=["mcp", "--root", root])
        async with stdio_client(server) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await verify(client, Path(root))


asyncio.run(main())
