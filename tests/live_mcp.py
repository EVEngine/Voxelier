import json, sys, asyncio, shutil, tempfile, base64, subprocess
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    out = Path(sys.argv[2]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(out / "Origin", Path(tmp) / "Origin")
        params = StdioServerParameters(
            **json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        "tools/mcp_server.py",
                        "config",
                        "--projects",
                        "--root",
                        tmp,
                        "--voxelier",
                        str(Path(sys.argv[1]).resolve()),
                    ]
                )
            )["mcpServers"]["voxelier"]
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as c:
            await c.initialize()

            async def observe(name, args, shot):
                r = await c.call_tool(name, args)
                assert not r.isError, str(r)[:400]
                report = r.structuredContent
                assert "preview" in report, str(report)[:400]
                (out / (shot + ".png")).write_bytes(base64.b64decode(r.content[1].data))
                print(shot, report["preview"], flush=True)
                return report["preview"]

            a = await observe(
                "voxelier_live",
                dict(
                    source="Origin",
                    follow=True,
                    camera=dict(
                        eye=[1201, 796, 26],
                        target=[1186, 834, 5],
                        radius=125,
                        detail=95,
                    ),
                ),
                "BeaconBefore",
            )
            b = await observe(
                "voxelier_revision",
                json.loads(Path("examples/atlas_east.json").read_bytes()),
                "BeaconAfter",
            )
            assert (
                a["frame"] == 1
                and b["frame"] == 2
                and b["uploads"] == 1
                and b["changed"] == ["9_6"]
            )
            assert (out / "BeaconBefore.png").read_bytes() != (
                out / "BeaconAfter.png"
            ).read_bytes()


asyncio.run(main())
