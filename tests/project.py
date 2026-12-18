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
