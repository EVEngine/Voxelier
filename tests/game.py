"""Cross-format UV sampling, high resolution, GLB meshing, skin and clip checks."""
import base64
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

exe = Path(sys.argv[1]).resolve()
examples = Path(__file__).resolve().parents[1]/'examples'


def run(*args, fail=False):
    p = subprocess.run([exe,*args], cwd=root, capture_output=True, timeout=60)
    assert (p.returncode == 0) != fail, (args,p.stderr)
    if not fail:
        return json.loads(p.stdout)


def chunk(tag,payload):
    return struct.pack('>I',len(payload))+tag+payload+struct.pack('>I',zlib.crc32(tag+payload))


def texture():
    image = b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',2,2,8,2,0,0,0))
    image += chunk(b'IDAT',zlib.compress(bytes([0,255,0,0,0,255,0,0,0,0,255,255,255,255])))+chunk(b'IEND',b'')
    (root/'uv.png').write_bytes(image)
    (root/'uv.mtl').write_text('newmtl colors\nmap_Kd uv.png\n')
    (root/'uv.obj').write_text('mtllib uv.mtl\nusemtl colors\nv 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\n'
                               'vt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\nf 1/1 2/2 3/3 4/4\n')
    raw = struct.pack('<12f8f6H',0,0,0,1,0,0,1,0,-1,0,0,-1,0,1,1,1,1,0,0,0,0,1,2,0,2,3)
    encode = lambda x:base64.b64encode(x).decode()
    doc = dict(asset={'version':'2.0'},buffers=[dict(byteLength=len(raw),uri='data:application/octet-stream;base64,'+encode(raw))],
               bufferViews=[dict(buffer=0,byteLength=48),dict(buffer=0,byteOffset=48,byteLength=32),
                            dict(buffer=0,byteOffset=80,byteLength=12)],
               accessors=[dict(bufferView=0,componentType=5126,count=4,type='VEC3'),
                          dict(bufferView=1,componentType=5126,count=4,type='VEC2'),
                          dict(bufferView=2,componentType=5123,count=6,type='SCALAR')],
               meshes=[dict(primitives=[dict(attributes={'POSITION':0,'TEXCOORD_0':1},indices=2,material=0)])],
               nodes=[dict(mesh=0)],scenes=[dict(nodes=[0])],scene=0,
               images=[dict(uri='data:image/png;base64,'+encode(image))],textures=[dict(source=0)],
               materials=[dict(pbrMetallicRoughness=dict(baseColorTexture=dict(index=0)))])
    (root/'uv.gltf').write_text(json.dumps(doc))
    doc['buffers']=[dict(byteLength=len(raw)+len(image))]
    doc['bufferViews'].append(dict(buffer=0,byteOffset=len(raw),byteLength=len(image)))
    doc['images']=[dict(bufferView=3,mimeType='image/png')]
    js=json.dumps(doc).encode()
    js+=b' '*(-len(js)%4)
    raw+=image
    raw+=b'\0'*(-len(raw)%4)
    (root/'uv.glb').write_bytes(struct.pack('<4sII',b'glTF',2,28+len(js)+len(raw))+
        struct.pack('<I4s',len(js),b'JSON')+js+struct.pack('<I4s',len(raw),b'BIN\0')+raw)
    for ext in ('obj','gltf','glb'):
        name=ext+'.vox'
        stats=run('voxelize','uv.'+ext,name,'256','surface')
        assert stats=={'size':[256,256,1],'voxels':65536},stats
        data=(root/name).read_bytes()
        colors=data.index(b'RGBA')+12
        cells=data.index(b'XYZI')+16
        probes={}
        for x,y,z,id in struct.iter_unpack('BBBB',data[cells:cells+4*65536]):
            if x in (32,200) and y in (32,200):
                probes[x,y]=tuple(data[colors+(id-1)*4:colors+(id-1)*4+3])
        assert probes=={(32,32):(0,0,255),(200,32):(255,255,255),(32,200):(255,0,0),(200,200):(0,255,0)},probes
    gradient = b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',32,32,8,2,0,0,0))
    rows=b''.join(b'\0'+b''.join(bytes((8*x,8*y,100)) for x in range(32)) for y in range(32))
    (root/'uv.png').write_bytes(gradient+chunk(b'IDAT',zlib.compress(rows))+chunk(b'IEND',b''))
    run('voxelize','uv.obj','gradient.vox','32','surface')
    assert run('inspect','gradient.vox')['colors']==255
    (root/'uv.mtl').write_text('newmtl colors\nmap_Kd ../uv.png\n')
    run('voxelize','uv.obj','bad.vox','8','surface',fail=True)


def game():
    (root/'block.nut').write_text('size(16,16,16);color(1,0xff00aa);box(0,0,0,15,15,15,1);')
    run('build','block.nut','block.vox')
    for lod in range(5):
        stats=run('game','block.vox',f'block{lod}.glb',str(lod))
        assert stats['quads']==6 and stats['faces']==6*(16>>lod)**2
    assert run('voxelize','block0.glb','again.vox','16','solid')['voxels']==4096
    run('build',examples/'scout.nut','scout.vox')
    rig=json.loads((examples/'rig.json').read_text())
    args=dict(source='scout.vox',output='scout.glb',lod=0,rig=rig)
    (root/'args.json').write_text(json.dumps(args))
    stats=run('call','voxelier_game','args.json')
    assert stats['joints']==5 and stats['quads']<stats['faces']
    data=(root/'scout.glb').read_bytes()
    magic,version,size,n=struct.unpack_from('<4sIII',data)
    assert magic==b'glTF' and version==2 and size==len(data)
    doc=json.loads(data[20:20+n])
    assert len(doc['animations'][0]['channels'])==4 and len(doc['skins'][0]['joints'])==5
    for p in doc['meshes'][0]['primitives']:
        assert {'JOINTS_0','WEIGHTS_0','NORMAL','POSITION'}<=p['attributes'].keys()
    rig[1]['parent']=1
    (root/'bad.json').write_text(json.dumps(rig))
    run('game','scout.vox','bad.glb','0','bad.json',fail=True)
    assert not (root/'bad.glb').exists()


with tempfile.TemporaryDirectory() as d:
    root=Path(d)
    texture()
    game()
