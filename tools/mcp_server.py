"""Print a client config, check installation, or serve native tools plus local CLIP."""
import argparse
import asyncio
import base64
import json
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

import workspace
import world

VISION = "voxelier_vision"
GUIDE = """Start with voxelier_doctor and voxelier_files. All filenames are relative to the configured
workspace, with no directories. Always choose a fresh output name.
For a front/right/back/left sheet use voxelier_iterate, or voxelier_vision with an English goal.
Use voxelier_analyze and, when available, voxelier_preview on the output. Compare holdout scores before accepting
art edits. Export via voxelier_game with lod 0 and rig [] for a static GLB.
For a PACK call voxelier_models then voxelier_extract before editing."""
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["source", "output", "category", "goal"],
    "properties": {
        "source": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,96}[.](png|jpg|jpeg)$"},
        "output": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,96}[.]vox$"},
        "category": {"enum": ["character", "building", "plant", "prop"], "type": "string"},
        "goal": {"type": "string", "minLength": 1, "maxLength": 512},
        "edge": {"type": "integer", "minimum": 16, "maximum": 96, "default": 48},
        "rounds": {"type": "integer", "minimum": 1, "maximum": 3, "default": 2},
        "tone": {"type": "string", "enum": ["warm", "cool"]}
    }
}


def leaf(root, name, key):
    if not re.fullmatch(SCHEMA["properties"][key]["pattern"], name):
        raise ValueError("Use a simple workspace filename with the correct extension")
    if re.fullmatch(r"CON|AUX|PRN|NUL|COM[0-9]|LPT[0-9]", name.split(".")[0], re.I):
        raise ValueError("Reserved device name")
    path = root/name
    if key == "source":
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 32*1024*1024:
            raise ValueError("Use a regular unlinked image up to 32 MiB")
    elif path.is_symlink() or path.exists():
        raise ValueError("Choose a new output filename")
    return path


def direct(args, clip, inputs):
    import vision
    from jsonschema import validate
    validate(inputs, SCHEMA)
    if not inputs["goal"].strip():
        raise ValueError("Provide an English visual goal")
    image = leaf(args.root, inputs["source"], "source")
    output = leaf(args.root, inputs["output"], "output")
    def run(*cmd):
        proc = subprocess.run([args.voxelier, *cmd], capture_output=True, timeout=180)
        if proc.returncode:
            raise ValueError(proc.stderr.decode(errors="replace")[:240])
        return json.loads(proc.stdout)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        sheet = folder/("sheet"+image.suffix)
        sheet.write_bytes(image.read_bytes())
        initial = folder/"initial.vox"
        report = run("iterate", sheet, initial, inputs["category"], str(int(inputs.get("edge",48))), "6")
        report["category"] = inputs["category"]
        selected, result = vision.direct(clip, run, sheet, initial, report, folder/"vision",
                                         inputs["goal"], int(inputs.get("rounds",2)), inputs.get("tone"))
        png = (folder/"vision"/(selected.stem+"-three-quarter.png")).read_bytes()
        data = selected.read_bytes()
        result["output"] = output.name
        result["edits"] = [t["edit"] for t in result["trials"] if t["accepted"]]
        result["reviewHoldout"] = result["after"]["holdout"] < result["before"]["holdout"]
        result["analysis"] = run("analyze", selected)
        result["analysis"].pop("details", None)
        result["next"] = ["voxelier_preview", "voxelier_game"]
        # Trial names are temporary and never accessible as workspace paths.
        result.pop("selected")
        for trial in result["trials"]:
            trial.pop("file")
    with output.open("xb") as f:
        try:
            f.write(data)
            f.flush()
        except OSError:
            f.close()
            output.unlink()
            raise
    return result, base64.b64encode(png).decode("ascii")


async def serve(args, clip, status):
    from mcp import ClientSession, StdioServerParameters, types
    from mcp.client.stdio import stdio_client
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server
    from mcp.server.lowlevel.helper_types import ReadResourceContents
    native = StdioServerParameters(command=str(args.voxelier), args=["mcp", "--root", str(args.root)])
    async with stdio_client(native) as streams, ClientSession(*streams) as client:
        hello = await client.initialize()
        tools = list((await client.list_tools()).tools)
        if clip is not None:
            tools.append(types.Tool(name=VISION, inputSchema=SCHEMA,
                description="Direct a four-view sheet with local CLIP. Returns new VOX, preview, scores and decisions.",
                annotations=types.ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                                  idempotentHint=False, openWorldHint=False)))
        guide = GUIDE
        if args.projects:
            guide += (" Use voxelier_session status to resume, voxelier_search to find assets, "
                      "and voxelier_batch with revision, steps and fresh outputs to edit. "
                      "Bind step outputs with as and use @alias inside subsequent steps. "
                      "For large layouts call voxelier_plan with size, assets and nodes, then voxelier_tasks. "
                      "Use voxelier_validate_world before voxelier_export_world.")
            for name, (desc, schema) in {**workspace.SPECS,**world.SPECS}.items():
                tools.append(types.Tool(name=name, description=desc, inputSchema=schema,
                    annotations=types.ToolAnnotations(readOnlyHint=name==workspace.SEARCH or name in world.READ_ONLY, destructiveHint=False,
                        idempotentHint=name==workspace.SEARCH or name in world.READ_ONLY, openWorldHint=False)))
        live=editor=None
        if status.get("liveExecutable"):
            import editor as shared_editor
            editor=shared_editor.Session(args.root,args.voxelier)
            fields=world.schema(action="string",batch="object",source="string",seq="integer",id="string",copy="string",camera="object",query="string",at="array",output="string",eye="array",target="array",view="string",frame="integer",u="number",v="number")
            fields["required"]=["action"]
            tools.append(types.Tool(name="voxelier_editor",description="Shared local editor. open(source, optional camera with eye,target) once, share returned private URL with the user. state, frames, search(query). Supply current seq for changes (frame latest edit), locate(id), camera(eye,target), pick(view,frame,u,v normalized), move(id,at integer XYZ,output new revision). Gravity: drop with current seq, selected id, at integer release XYZ, output, optional copy (fresh instance name, required for anchored objects). For Jolt use simulate(seq,output,batch) with batch {area:[x,y,width,depth],library,bodies:[{id,asset,at:[x,y,z],velocity,spin,mass,friction,bounce}]}. Last five fields optional. Alternatively batch {area,library,seed,attempts,effects:[{kind,id,asset,at,count,strength}]}. Kinds rubble, cargo, logs or collapse. For collapse replace count with chunk and optionally replace asset and at with target to fracture a standalone instance. In preview use effect(seq,id) to inspect a group or omit id for all. New IDs only. For structural damage use simulate with batch {area,library,seed,attempts,structure:{members:{instanceId:{role,capacity?,weight?,impactLimit?}},hit:[x,y,z],radius,delay}}. Roles column/wall/beam/roof. Set impactLimit in N s on neighboring members to enable Jolt impact feedback. Inspect striker, impulse, peakImpulse and tick. Use picked world cell from pick. Inspect placement.structure for supports, loads, failure reasons and waves. Inspect placement and three views. Use confirm or cancel with updated seq. Images in perspective, plan, side order.",inputSchema=fields))
            import live_preview
            live=live_preview.Preview(args.root,live_preview.executable(args.voxelier))
            tools.append(types.Tool(name="voxelier_live",description="Render a local Atlas source directory with a persistent Vulkan camera {eye,target,velocity,radius,detail,cpuBytes,gpuBytes}. Set follow to attach PNG previews to subsequent published revisions.",inputSchema=dict(world.schema(source="string",camera="object",follow="boolean"),required=["source","camera"])))
        server = Server("voxelier", version=hello.serverInfo.version, instructions=guide)
        lock = asyncio.Lock()

        @server.list_resources()
        async def resources():
            return (await client.list_resources()).resources

        @server.read_resource()
        async def read_resource(uri):
            if str(uri) == "voxelier://guide/workflows":
                return [ReadResourceContents(json.dumps(status), "application/json")]
            return [ReadResourceContents(r.text, r.mimeType) for r in (await client.read_resource(uri)).contents]

        @server.list_prompts()
        async def prompts():
            return (await client.list_prompts()).prompts

        @server.get_prompt()
        async def prompt(name, arguments):
            return await client.get_prompt(name, arguments)

        @server.list_tools()
        async def listing():
            return tools

        @server.call_tool(validate_input=False)
        async def invoke(name, arguments):
            if editor and name=="voxelier_editor":
                return await asyncio.to_thread(editor.invoke,types,arguments)
            if live and name=="voxelier_live":
                return await live.observe(types,arguments)
            if name == "voxelier_doctor" and not arguments:
                return status
            if args.projects and (name in workspace.SPECS or name in world.SPECS):
                context = server.request_context
                token = getattr(context.meta, "progressToken", None)
                loop = asyncio.get_running_loop()
                async def emit(done,total,title):
                    if token is not None:
                        await context.session.send_progress_notification(token, done, total, title)
                def progress(done,total,title):
                    future = asyncio.run_coroutine_threadsafe(emit(done,total,title), loop)
                    future.result(timeout=20)
                try:
                    if name in world.SPECS:
                        result=await asyncio.to_thread(world.execute,args.root,args.voxelier,name,arguments,progress)
                        if live and name in ("voxelier_revision","voxelier_atlas") and result.get("output"):
                            try:
                                await asyncio.to_thread(editor.follow,arguments["source"],result)
                            except Exception as exc:
                                result["editorError"]=str(exc)[:400]
                            return await live.after(types,arguments["source"],result)
                        return result
                    def apply_vision(stage, inputs):
                        isolated = argparse.Namespace(root=stage, voxelier=args.voxelier)
                        return direct(isolated, clip, inputs)[0]
                    async def execute():
                        return await asyncio.to_thread(workspace.execute, args.root, args.voxelier,
                                                       name, arguments, progress, apply_vision if clip else None)
                    if name==workspace.BATCH and clip and any(
                            s.get("tool") in ("vision", VISION) for s in arguments.get("steps", [])):
                        async with lock:
                            result = await execute()
                    else:
                        result = await execute()
                except Exception as exc:
                    error = {"tool": name, "error": str(exc)[:500],
                             "hint":"Check project status, revision, asset hashes and new output names."}
                    return types.CallToolResult(isError=True, structuredContent=error,
                        content=[types.TextContent(type="text", text=json.dumps(error))])
                if name == workspace.BATCH:
                    n = len(result["steps"])
                    await emit(n,n,"committed")
                return result
            if name != VISION:
                return await client.call_tool(name, arguments)
            if clip is None:
                raise ValueError(status["visionDiagnostic"])
            async with lock:
                try:
                    report, png = await asyncio.to_thread(direct, args, clip, arguments)
                except Exception as exc:
                    error = {"error": str(exc)[:400], "tool": name,
                             "hint": "Check voxelier_files, sheet layout, goal and new output filename."}
                    return types.CallToolResult(isError=True, structuredContent=error,
                        content=[types.TextContent(type="text", text=json.dumps(error))])
                return types.CallToolResult(structuredContent=report, content=[
                    types.TextContent(type="text", text=json.dumps(report)),
                    types.ImageContent(type="image", mimeType="image/png", data=png)])

        async with stdio_server() as (reader, writer):
            try:
                await server.run(reader, writer, server.create_initialization_options())
            finally:
                if live:
                    await asyncio.to_thread(editor.close)
                    await live.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["config", "check", "serve"])
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--voxelier", type=Path, required=True)
    p.add_argument("--model", type=Path)
    p.add_argument("--projects", action="store_true", help="Enable batch, history and asset tools with the MCP SDK")
    args = p.parse_args()
    args.projects = args.projects or bool(args.model)
    args.root = args.root.resolve()
    args.voxelier = args.voxelier.resolve()
    if not args.root.is_dir() or not args.voxelier.is_file():
        p.error("Use an existing workspace directory and executable file")
    if args.model:
        args.model = args.model.resolve()
    if args.mode == "config":
        command = [str(args.voxelier), "mcp", "--root", str(args.root)]
        if args.projects:
            command = [sys.executable, str(Path(__file__).resolve()), "serve", "--root", str(args.root),
                       "--voxelier", str(args.voxelier), "--projects"]
            if args.model:
                command.extend(["--model", str(args.model)])
        print(json.dumps({"mcpServers":{"voxelier":{"command": command[0], "args": command[1:]}}}, indent=2))
        return
    status = json.loads(subprocess.check_output([args.voxelier, "doctor"], timeout=15))
    clip = None
    sdk = False
    if args.projects:
        try:
            import mcp
            import live_preview
            status["liveExecutable"]=live_preview.executable(args.voxelier).is_file()
            status["toolCount"]+=2*int(status["liveExecutable"])
            sdk = True
            status.update(projects=True, toolCount=status["toolCount"]+len(workspace.SPECS)+len(world.SPECS))
        except ImportError:
            status["projectsDiagnostic"] = "Install mcp==1.30.0 for project tools"
    if sdk and args.model:
        try:
            if not status["renderer"]:
                raise ValueError("Use the engine build for vision")
            import vision
            clip = vision.Clip(args.model)
            status.update(vision=True, toolCount=status["toolCount"]+1, modelRevision=vision.REV)
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            status["visionDiagnostic"] = str(exc)[:300]+" | Install requirements-mcp.txt and run fetch_clip.py"
    if args.mode == "check":
        print(json.dumps(status, indent=2))
        return int((args.projects and not sdk) or (args.model is not None and clip is None))
    if not sdk:
        if args.projects:
            print(status['projectsDiagnostic'], file=sys.stderr)
        return subprocess.call([args.voxelier,"mcp","--root",args.root])
    asyncio.run(serve(args, clip, status))


if __name__ == "__main__":
    sys.exit(main())
