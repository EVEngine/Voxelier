"""One private Vulkan process per project MCP session."""

import asyncio
import base64
import json
import tempfile
from pathlib import Path

from revisions import directory


def executable(cli):
    return cli.with_name("voxelier_live" + cli.suffix)


class Preview:
    def __init__(self, root, exe):
        self.root = root
        self.exe = exe
        self.lock = asyncio.Lock()
        self.tmp = tempfile.TemporaryDirectory()
        self.proc = None
        self.source = None
        self.camera = None

    async def shutdown(self):
        if self.proc and self.proc.returncode is None:
            self.proc.kill()
            await self.proc.wait()
        self.proc = None

    async def close(self):
        await self.shutdown()
        self.tmp.cleanup()

    async def capture(self, types, source, camera, result):
        directory(self.root, source)
        if not self.proc or self.proc.returncode is not None:
            self.proc = await asyncio.create_subprocess_exec(
                str(self.exe),
                str(self.root),
                self.tmp.name,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                limit=4194304,
            )
        payload = json.dumps(
            dict(camera, atlas=source, stop=False, settle=True), allow_nan=False
        )
        try:
            self.proc.stdin.write((payload + "\n").encode())
            await self.proc.stdin.drain()
            line = await asyncio.wait_for(self.proc.stdout.readline(), 90)
            if not line:
                raise RuntimeError(
                    "Vulkan preview stopped. Check device and Vulkan loader."
                )
            report = json.loads(line)
        except BaseException:
            await self.shutdown()
            raise
        if "error" in report:
            raise ValueError(report["error"])
        png = (Path(self.tmp.name) / "frame.png").read_bytes()
        data = dict(result, preview=report)
        return types.CallToolResult(
            structuredContent=data,
            content=[
                types.TextContent(type="text", text=json.dumps(data)),
                types.ImageContent(
                    type="image",
                    mimeType="image/png",
                    data=base64.b64encode(png).decode(),
                ),
            ],
        )

    async def observe(self, types, args):
        async with self.lock:
            response = await self.capture(types, args["source"], args["camera"], {})
            self.source = args["source"] if args.get("follow") else None
            self.camera = args["camera"]
            return response

    async def after(self, types, source, result):
        async with self.lock:
            if source != self.source:
                return result
            self.source = result["output"]
            try:
                return await self.capture(types, self.source, self.camera, result)
            except Exception as exc:
                # The snapshot has already committed even if rendering fails.
                return dict(result, previewError=str(exc)[:400])
