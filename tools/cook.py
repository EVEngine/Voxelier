"""Publish independent LOD packages through the EVEngine SDK, never overwriting existing output."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import tempfile
import uuid


def default_target():
    system = platform.system().lower()
    machine = platform.machine().lower().replace("amd64", "x86_64").replace("aarch64", "arm64")
    if system == "windows":
        return "windows-x86_64-vulkan"
    if system == "linux" and machine == "x86_64":
        return "linux-x86_64-vulkan"
    if system == "darwin" and machine == "arm64":
        return "macos-arm64-vulkan"
    return "windows-x86_64-vulkan"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--name", required=True, help="Stable globally unique project asset name")
    parser.add_argument("--voxelier", default="voxelier")
    parser.add_argument("--eve", default="eve")
    parser.add_argument("--target", default=default_target())
    parser.add_argument("--levels", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--rig", type=Path)
    args = parser.parse_args()
    dest = args.destination.resolve()
    if dest.exists() or dest.is_symlink():
        parser.error("choose a new destination directory")
    if not args.name or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-" for c in args.name):
        parser.error("use an ASCII asset name")
    manifest = {"name": args.name, "target": args.target, "levels": []}
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp)/"assets"
        stage.mkdir()
        for level in range(args.levels):
            stem = f"{args.name}_lod{level}"
            glb, eva, pack = [stage/(stem+suffix) for suffix in (".glb",".eva",".evpack")]
            package = str(uuid.uuid5(uuid.NAMESPACE_URL,"urn:voxelier:"+stem))
            cmd = [args.voxelier,"game",args.source,glb,str(level)]
            if args.rig:
                cmd.append(args.rig)
            stats = json.loads(subprocess.check_output(cmd,timeout=180))
            for command in [
                ["import",glb,"--from","gltf","--out",eva,"--package-id",package,"--name",stem,"--version","1.0.0"],
                ["validate",eva],["cook",eva,"--target",args.target,"--out",pack],["validate",pack]
            ]:
                subprocess.run([args.eve,"asset",*command],check=True,timeout=180)
            stats.update(glb=glb.name,eva=eva.name,evpack=pack.name,package=package)
            manifest["levels"].append(stats)
        (stage/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf8")
        stage.rename(dest)
    print(json.dumps(manifest))


if __name__ == "__main__":
    main()
