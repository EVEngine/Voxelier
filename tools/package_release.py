"""Build and consume one release ZIP from a native Release build."""
from pathlib import Path
import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile

tag, flavor, build = sys.argv[1:]
if not re.fullmatch(r"v\d+\.\d+\.\d+", tag) or flavor not in ("core", "engine"):
    raise SystemExit("expected vMAJOR.MINOR.PATCH core|engine build-dir")
system = platform.system().lower().replace("darwin", "macos")
arch = platform.machine().lower().replace("amd64", "x86_64").replace("aarch64", "arm64")
name = f"voxelier-{flavor}-{system}-{arch}-{tag}"
exe = "voxelier.exe" if system == "windows" else "voxelier"
binary = Path(build) / exe
if (Path(build)/"Release"/exe).is_file():
    binary = Path(build)/"Release"/exe
dist = Path("dist").resolve()
dist.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    stage = root/name
    stage.mkdir()
    shutil.copy2(binary, stage/exe)
    for folder in ("examples", "benchmark", "stdlib", "tools", "docs"):
        shutil.copytree(folder, stage/folder, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2("README.md", stage)
    for dep in ("cgltf/LICENSE", "stb/LICENSE", "nlohmann/LICENSE.MIT", "squirrel/COPYRIGHT"):
        shutil.copy2(Path("third_party")/dep, stage/dep.replace("/", "-"))
    if flavor == "engine":
        shutil.copy2(binary.with_name("voxelier_live" + binary.suffix), stage)
        shutil.copy2(binary.with_name("voxelier_rigid" + binary.suffix), stage)
        engine = Path("third_party/EVEngine")
        shutil.copy2(engine/"third-party/jolt/LICENSE", stage/"Jolt-license.txt")
        for path in engine.glob("LICENSE*"):
            shutil.copy2(path, stage/("EVEngine-" + path.name))
        shutil.copy2(engine/"third-party/glm/copying.txt", stage/"GLM-license.txt")
    archive = shutil.make_archive(str(root/name), "zip", root, name)
    test = root/"extract"/name
    shutil.unpack_archive(archive, test.parent)
    cli = test/exe
    cli.chmod(0o755)
    version = subprocess.check_output([cli, "--version"], cwd=test, text=True).strip()
    if version != "Voxelier " + tag[1:]:
        raise SystemExit("unexpected package version " + version)
    status = json.loads(subprocess.check_output([cli, "doctor"], cwd=test, timeout=15))
    tools = json.loads(subprocess.check_output([cli, "tools"], cwd=test, timeout=15))
    config = json.loads(subprocess.check_output([sys.executable, "tools/mcp_server.py", "config",
                        "--voxelier", cli, "--root", test], cwd=test, timeout=15))["mcpServers"]["voxelier"]
    if (status["renderer"] != (flavor == "engine") or status["toolCount"] != len(tools)
            or Path(config["command"]) != cli.resolve() or config["args"] != ["mcp","--root",str(test.resolve())]):
        raise SystemExit("unexpected packaged MCP configuration")
    workspace = test/"workspace"
    workspace.mkdir()
    shutil.copyfile(test/"examples/scenes/village.json", workspace/"village.json")
    subprocess.run([sys.executable, "tools/workspace.py", "--voxelier", cli, "--root", workspace,
                    "batch", "examples/batch.json"], cwd=test, check=True, timeout=90)
    if (workspace/"village01.glb").read_bytes()[:4] != b"glTF":
        raise SystemExit("packaged workspace batch failed")
    subprocess.run([sys.executable, "tools/benchmark.py", "--voxelier", cli, "--check"],
                   cwd=test, check=True, timeout=240)
    if flavor == "engine":
        subprocess.run([cli, "build", "examples/materials.nut", "materials.vox"],
                       cwd=test, check=True, timeout=60)
        subprocess.run([cli, "render", "materials.vox", "--output", "view.png",
                        "--device", "cpu", "--size", "128"], cwd=test, check=True, timeout=60)
        if not (test/"view.png").read_bytes().startswith(b"\x89PNG"):
            raise SystemExit("missing rendered image")
    shutil.copy2(archive, dist)
