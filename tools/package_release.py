"""Build and consume one release ZIP from a native Release build."""
from pathlib import Path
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
        engine = Path("third_party/EVEngine")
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
