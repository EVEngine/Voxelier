"""Independent image and XYZI checks for registered orthographic views."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

exe = Path(sys.argv[1]).resolve()
examples = Path(__file__).resolve().parents[1]/"examples"


def run(*args, fail=False):
    p = subprocess.run([exe,*args],cwd=root,capture_output=True,timeout=45)
    assert (p.returncode == 0) != fail, (args,p.stderr)
    if not fail:
        return json.loads(p.stdout)


def write(name, data):
    (root/name).write_text(json.dumps(data),encoding="utf8")


def cells(name):
    data = (root/name).read_bytes()
    n = data.index(b"XYZI")
    size = struct.unpack_from("<I",data,n+12)[0]
    return {(x,y,z) for x,y,z,c in struct.iter_unpack("BBBB",data[n+16:n+16+size*4])}


def chunk(tag, data):
    return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))


def background():
    # An enclosed white center must survive the edge-connected flood fill.
    header = struct.pack(">IIBBBBB",7,7,8,2,0,0,0)
    rows = b"".join(b"\0"+b"".join(bytes([10 if max(abs(x-3),abs(y-3))==1 else 255])*3
                     for x in range(7)) for y in range(7))
    data = b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",header)+chunk(b"IDAT",zlib.compress(rows))+chunk(b"IEND",b"")
    (root/"test.png").write_bytes(data)
    run("cutout","test.png","clean.png","12")
    assert run("reference","clean.png","tile.vox","3","1","flat","2")["voxels"] == 9
    run("cutout","test.png","clean.png","12",fail=True)


def reconstruct():
    run("build",examples/"scout.nut","scout.vox")
    plan = {"size":[9,7,16],"views":{}}
    for axis in ("front","back","left","right","top","bottom"):
        run("project","scout.vox",axis+".png",axis,"color")
        run("project","scout.vox",axis+"-depth.png",axis,"depth")
        plan["views"][axis]={"image":axis+".png"}
    write("hull.json",plan)
    hull = run("reconstruct","hull.json","hull.vox")
    assert hull["voxels"]==387 and hull["after"]["agreement"]==1
    for axis, view in plan["views"].items():
        view["depth"]=axis+"-depth.png"
    write("full.json",plan)
    target = cells("scout.vox")
    assert len(target)==368
    assert run("compare","scout.vox","full.json")["agreement"]==1
    assert run("reconstruct","full.json","full.vox")["after"]["agreement"]==1
    assert cells("full.vox")==target
    carved = run("correct","hull.vox","full.json","fixed.vox")
    assert carved["removed"]==19 and carved["before"]["agreement"]<1 and carved["after"]["agreement"]==1
    assert cells("fixed.vox")==target
    write("remove.json",dict(source="scout.vox",output="damaged.vox",
          program={"edits":[["select",0,0,15,8,6,15],["clear"]]}))
    run("call","voxelier_process","remove.json")
    assert run("correct","damaged.vox","full.json","added.vox")["added"]>0
    assert cells("added.vox")==target
    for bad in [{"front":{"image":"front.png"},"back":{"image":"back.png"}},
                {"front":{"image":"../front.png"},"right":{"image":"right.png"}},
                {"front":{"image":"front.png","depth":"top.png"},"right":{"image":"right.png"}}]:
        write("bad.json",dict(size=plan["size"],views=bad))
        run("reconstruct","bad.json","bad.vox",fail=True)
        assert not (root/"bad.vox").exists()


def feedback():
    # Known 16-cube with four full-height chamfers. Orthographic masks alone
    # cannot distinguish this geometry from a solid cube.
    truth = {(x,y,z) for x in range(16) for y in range(16) for z in range(16)
             if x not in (0,15) or y not in (0,15)}
    def pixel(u,v):
        x = u%24-4
        z = 19-v%24
        if not (0 <= x < 16 and 0 <= z < 16):
            return bytes([255]*3)
        view = 2*(v//24)+u//24
        ray = ((x,t,z) if view % 2 == 0 else (15-t,x,z) for t in range(16))
        hit = next(p for p in ray if p in truth)
        return bytes([25,180,30] if hit[0] in (0,15) else [220,30,50])
    rows = b"".join(b"\0"+b"".join(pixel(x,y) for x in range(48)) for y in range(48))
    header = struct.pack(">IIBBBBB",48,48,8,2,0,0,0)
    (root/"corners.png").write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",header)+
                                    chunk(b"IDAT",zlib.compress(rows))+chunk(b"IEND",b""))
    run("author","corners.png","cube.vox","building","16")
    assert len(cells("cube.vox")) == 4096
    result = run("iterate","corners.png","fit.vox","building","16","6")
    assert cells("fit.vox") == truth
    trace = result["feedback"]
    assert trace["before"]["rgbMAE"] > trace["after"]["rgbMAE"] == 0
    assert trace["accepted"] == 1 and not trace["trials"][-1]["accepted"]
    for invalid in ("0","7"):
        run("iterate","corners.png","invalid.vox","building","16",invalid,fail=True)
        assert not (root/"invalid.vox").exists()


with tempfile.TemporaryDirectory() as folder:
    root=Path(folder)
    background()
    feedback()
    reconstruct()
