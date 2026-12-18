"""Integration test with the public SDK and the actual generated client configuration."""
import asyncio
import base64
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

repo = Path(__file__).resolve().parents[1]
cli = Path(sys.argv[1]).resolve()
model = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None


async def check(root, weights, ready):
    flags = ["--root", root, "--voxelier", cli, "--model", weights]
    server = [sys.executable, repo/"tools/mcp_server.py"]
    diag = subprocess.run([*server,"check",*flags], capture_output=True, timeout=60)
    assert diag.returncode == (0 if ready else 1), diag.stderr
    config = json.loads(subprocess.check_output([*server,"config",*flags]))["mcpServers"]["voxelier"]
    async with stdio_client(StdioServerParameters(**config)) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = {t.name for t in (await client.list_tools()).tools}
        status = (await client.call_tool("voxelier_doctor", {})).structuredContent
        assert status == json.loads(diag.stdout) and status["toolCount"] == len(tools), (status, diag.stdout, len(tools))
        assert ("voxelier_vision" in tools) == ready
        resources = (await client.list_resources()).resources
        assert len(resources) == 2
        for item in resources:
            raw = (await client.read_resource(item.uri)).contents[0]
            assert raw.mimeType == "application/json"
            data = json.loads(raw.text)
            assert data == status if "workflows" in str(item.uri) else "example" in data
        assert (await client.list_prompts()).prompts[0].name == "review_voxel"
        prompt = await client.get_prompt("review_voxel", {"source": "result.vox"})
        assert "result.vox" in prompt.messages[0].content.text
        assert "sheet.png" in (await client.call_tool("voxelier_files", {})).structuredContent["files"]
        if not ready:
            assert status["visionDiagnostic"]
            print("Native fallback verified")
            return
        kwargs = dict(source="sheet.png", category="character", output="result.vox",
                      goal="a colorful voxel robot with bright luminous eyes and a detailed sculpted face")
        for change in (dict(source="../sheet.png"),dict(output="../result.vox"),dict(output="CON.vox"),
                       dict(rounds=0),dict(edge=100),dict(goal=" "),dict(model="other")):
            reply = await client.call_tool("voxelier_vision", kwargs | change)
            assert reply.isError and not (root/"result.vox").exists()
        reply = await client.call_tool("voxelier_vision", kwargs)
        assert not reply.isError, reply.content[0]
        assert base64.b64decode(reply.content[1].data).startswith(b"\x89PNG")
        data = reply.structuredContent
        assert data["after"]["goal"] >= data["before"]["goal"]
        previous = (root/"result.vox").read_bytes()
        assert (await client.call_tool("voxelier_vision", kwargs)).isError
        assert previous == (root/"result.vox").read_bytes()
        native = await client.call_tool("voxelier_preview", dict(source="result.vox", view="iso"))
        assert not native.isError and native.content[1].mimeType == "image/png"
        export = await client.call_tool("voxelier_game", dict(source="result.vox",output="out.glb",lod=0,rig=[]))
        assert not export.isError and (root/"out.glb").read_bytes().startswith(b"glTF")
        assert (await client.call_tool("voxelier_inspect",dict(source="../out.vox"))).isError
        assert set(p.name for p in root.iterdir()) == {"sheet.png","result.vox","out.glb"}
        batch = {"project":"courier","steps":[
            {"tool":"vision","arguments":dict(kwargs,output="agent.vox"),"as":"hero"},
            {"tool":"analyze","arguments":{"source":"@hero"}},
            {"tool":"game","arguments":{"source":"@hero","output":"agent.glb","lod":0,"rig":[]},"as":"game"}]}
        result = await client.call_tool("voxelier_batch",batch)
        assert not result.isError, result
        assert result.structuredContent["steps"][0]["summary"]["edits"] == data["edits"]
        assert (root/"agent.vox").read_bytes() == previous
        assert (root/"agent.glb").read_bytes() == (root/"out.glb").read_bytes()
        print("CLIP batch matched sequential outputs")
        print("CLIP + preview + GLB + isolation passed", data["edits"])


async def main():
    with tempfile.TemporaryDirectory(prefix="Voxelier SDK ") as tmp:
        root = Path(tmp)
        shutil.copyfile(repo/"benchmark/v1/courier.png",root/"sheet.png")
        await check(root, root/"missing", False)
        if model:
            await check(root, model, True)


asyncio.run(main())
