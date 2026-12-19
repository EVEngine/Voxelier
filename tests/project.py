"""Exercise persistent CLI revisions and optional real SDK clients."""
import asyncio
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

repo = Path(__file__).resolve().parents[1]
cli = Path(sys.argv[1]).resolve()
demo = json.loads((repo/"examples/batch.json").read_text(encoding="utf8"))
project = {"project": "garden"}
next_batch = dict(project, revision=1, steps=[
    {"tool":"export", "arguments":{"source":"garden.json","output":"second.vox"},
     "as":"village","tags":["new"]}])


def prepare(root):
    for name in ["garden.json","village.json"]:
        shutil.copyfile(repo/"examples/scenes"/name,root/name)


def run(root, command, body, fail=False):
    path = root/"request.txt"
    path.write_text(json.dumps(body))
    p = subprocess.run([sys.executable, repo/"tools/workspace.py", "--root",root,"--voxelier",cli,
                        command,path],capture_output=True,timeout=90)
    assert (p.returncode != 0) == fail, (body,p.stderr)
    if fail:
        return p.stderr.decode()
    if command == "batch":
        assert json.loads(p.stderr.splitlines()[-1])["message"]=="committed"
    return json.loads(p.stdout)


def test(root):
    prepare(root)
    assert run(root,"project",dict(project,action="status"))["revision"] == 0
    failure = dict(demo,steps=demo["steps"][:1]+[
        {"tool":"extract","arguments":{"source":"@village","index":250,"output":"bad.vox"}}])
    assert "Step 2" in run(root,"batch",failure,True)
    assert not (root/"village01.vox").exists() and not list(root.glob(".voxelier*"))
    for field in ("../bad.vox","NUL.vox",".hidden.vox","existing.json"):
        if field=="existing.json":
            (root/field).write_text("safe")
        invalid = dict(demo,steps=[dict(tool="export",arguments=dict(source="garden.json",output=field))])
        run(root,"batch",invalid,True)
    assert (root/"existing.json").read_text()=="safe"
    a = run(root,"batch",demo)
    assert a["aliases"]["village"]=="village01.vox" and (root/"village01.glb").read_bytes()[:4]==b"glTF"
    assert run(root,"search",dict(project,query="村庄"))["total"]==1
    assert run(root,"search",{"query":".json","limit":1})["total"]==3
    assert run(root,"batch",next_batch)["revision"]==2
    assert "Stale" in run(root,"batch",next_batch,True)
    undo = run(root,"project",dict(project,action="undo",revision=2))
    assert undo["aliases"]==a["aliases"] and undo["redo"]==1 and (root/"second.vox").exists()
    redo = run(root,"project",dict(project,action="redo",revision=3))
    assert redo["aliases"]["village"]=="second.vox"
    run(root,"project",dict(project,action="undo"))
    branch = dict(next_batch,revision=5,steps=[dict(tool="export",arguments=dict(
        source="@village",output="branch.vox"),**{"as":"village"})])
    assert run(root,"batch",branch)["redo"]==0
    run(root,"project",dict(project,action="redo"),True)
    assert (root/"branch.vox").read_bytes()==(root/"village01.vox").read_bytes()
    (root/"village01.vox").write_bytes(b"changed")
    assert "changed" in run(root,"project",dict(project,action="undo"),True)
    assert run(root,"project",dict(project,action="status"))["revision"]==6
    print("CLI batch, recovery, search, branching, hashes and persistence passed")


async def sdk(root):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    prepare(root)
    config=json.loads(subprocess.check_output([sys.executable,repo/"tools/mcp_server.py","config",
        "--projects","--root",root,"--voxelier",cli]))["mcpServers"]["voxelier"]
    params=StdioServerParameters(**config)
    events=[]
    async def progress(done,total,title):
        events.append((done,total,title))
    async with stdio_client(params) as streams, ClientSession(*streams) as c:
        await c.initialize()
        tools=await c.list_tools()
        assert (await c.call_tool("voxelier_doctor",{})).structuredContent["toolCount"]==len(tools.tools)
        async def world_call(name,**kw):
            r=await c.call_tool("voxelier_"+name,kw)
            assert not r.isError,r
            return r.structuredContent
        cube=dict(size=[1,1,1],boxes=[[0,0,0,0,0,0,1]],anchors=dict(foot=[0,0,0]))
        scene=dict(size=[8,8,8],assets=dict(base=cube),palette=["fcab00"],nodes=dict(a=dict(asset="base")))
        await world_call("plan",brief=scene,output="one.json")
        assert (await world_call("tasks",source="one.json"))["missing"]==[]
        await world_call("prefab",source="one.json",output="two.json",key="cap",spec=cube)
        await world_call("anchor",source="two.json",output="three.json",key="base",anchor="top",point=[0,0,1])
        await world_call("place",source="three.json",output="four.json",key="b",spec=dict(asset="cap"))
        await world_call("snap",source="four.json",output="five.json",key="b",
                         link={"from":"foot","target":"a","to":"top"})
        assert (await world_call("compose",source="five.json"))["poses"]["b"]["at"]==[0,0,1]
        assert not (await world_call("validate_world",source="five.json"))["issues"]
        await world_call("overview",source="five.json",output="port.png")
        for ext in ("glb","vox"):
            await world_call("export_world",source="five.json",output="port."+ext)
        assert (await c.call_tool("voxelier_overview",dict(source="five.json",output="port.png"))).isError
        cube.update(anchors=dict(start=[0,0,0],end=[1,0,0]),ports=dict(
            start=dict(kind="dock",face=2,role="in"),end=dict(kind="dock",face=0,role="out")))
        await world_call("plan",brief=scene,output="dock.json")
        joined=await world_call("stitch",source="dock.json",output="joined.json",
                                steps=[dict(key="pier",asset="base",target="a")])
        assert joined["instances"]==2 and joined["stitch"]["connections"]["pier"]["snap"]["to"]=="end"
        scene["assets"]["lane"]=dict(size=[2,2,1],boxes=[[0,0,0,1,1,0,1]],
            anchors=dict(entry=[0,1,0],exit=[2,1,0]),
            ports=dict(entry=dict(kind="road",face=2),exit=dict(kind="road",face=0)))
        await world_call("plan",brief=scene,output="lane.json")
        route=dict(key="path",kind="road",pitch=2,start=[1,3,0],end=[7,3,0],modules=["lane"])
        result=await world_call("route",source="lane.json",output="paved.json",routes=[route])
        assert result["routes"]["path"]["tiles"]==4
        request=dict(key="city",pitch=4,entrances=dict(a=[2,6,0],b=[6,6,0]),links=[["a","b"]],
            colors=dict.fromkeys(["main","branch","border","deck","post","junction"],1))
        city=await world_call("network",source="lane.json",output="city.json",network=request)
        assert city["network"]["reachable"]==2 and city["network"]["verifiedSurfaceCells"]>0
        terraces=dict(size=[24,8,12],palette=["987654"],assets=dict(bank=dict(
            size=[8,8,2],boxes=[[0,0,0,7,7,1,1]])),nodes=dict(high=dict(asset="bank",at=[16,0,0])))
        await world_call("plan",brief=terraces,output="bank.json")
        terrain=dict(key="hill",pitch=8,entrances=dict(a=[4,4,0],b=[20,4,2]),
            links=[{"from":"a","to":"b"}],terrain=dict(ground=["bank"]),
            colors=dict.fromkeys(["main","border","ramp","stairs","deck","post","tunnel"],1))
        hill=await world_call("network",source="bank.json",output="hill.json",network=terrain)
        assert hill["network"]["counts"]["ramp"]==1 and hill["network"]["reachable"]==2
        valley=await world_call("nature",output="valley.json",landscape=dict(area=[0,0,64,64],seed=8,
            mountains=dict(height=20),river=dict(drop=6),plants=dict(count=8),clouds=dict(count=1)))
        assert valley["nature"]["river"]["connectedColumns"]==768
        assert not (await world_call("validate_world",source="valley.json"))["issues"]
        oasis=await world_call("nature",output="oasis.json",landscape=dict(area=[0,0,64,64],biomes=dict(base="desert"),plants=dict(count=5)))
        assert oasis["nature"]["biomes"]["coverage"]["desert"]
        atlas=await world_call("atlas",source="one.json",output="tiles",request={})
        assert atlas["atlas"]["pages"]==1
        spatial=await world_call("spatial",source="tiles",query=dict(area=[0,0,1,1]))
        assert spatial["total"]==1
        revised=await world_call("atlas",source="tiles",output="moved",request=dict(area=[0,0,4,4],put=dict(a=dict(asset="base",at=[1,1,0]))))
        assert revised["atlas"]["changed"]==["0_0"]
        streamed=await world_call("stream",source="tiles",query=dict(steps=["0_0","0_0"],capacity=1))
        assert streamed["hits"]==1 and streamed["loaded"]==1
        saved=await world_call("revision",source="tiles",output="snapshot",request=dict(action="edit",patch=dict(area=[0,0,4,4],put=dict(a=dict(asset="base",at=[2,2,0])))))
        assert saved["published"] and saved["seams"]["lost"]==0
        diff=await world_call("stream",source="snapshot",query=dict(action="diff",against="tiles"))
        assert diff["changed"]["nodes"]==["a"]
        print("All eighteen world SDK tools passed")
        reply=await c.call_tool("voxelier_batch",demo,progress_callback=progress)
        assert not reply.isError, reply
        assert [e[0] for e in events]==[0,1,2,3] and events[-1][-1]=="committed", events
        print(events)
        replies=await asyncio.gather(*(c.call_tool("voxelier_batch",next_batch) for _ in range(2)))
        assert sum(r.isError for r in replies)==1, replies
    async with stdio_client(params) as streams, ClientSession(*streams) as c:
        await c.initialize()
        projects=await c.call_tool("voxelier_session", {"action":"list"})
        assert projects.structuredContent["projects"]==["garden"], projects
        for action, expected in [("status","second.vox"),("undo","village01.vox"),("redo","second.vox")]:
            reply=await c.call_tool("voxelier_session",dict(project,action=action))
            assert reply.structuredContent["aliases"]["village"]==expected,reply
        reply=await c.call_tool("voxelier_search",dict(project,query="new"))
        assert reply.structuredContent["results"][0]["file"]=="second.vox"
        print("SDK progress, concurrent writers, restart and history passed")


with tempfile.TemporaryDirectory(prefix="Voxelier project ") as tmp:
    if "--sdk" in sys.argv:
        asyncio.run(sdk(Path(tmp)))
    else:
        test(Path(tmp))
