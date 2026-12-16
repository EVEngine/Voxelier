"""End-to-end professional authoring and mesh format fixtures."""
import base64
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

exe = Path(sys.argv[1]).resolve()
engine = sys.argv[2].lower() in ('on','1','true','yes')
examples = Path(__file__).resolve().parents[1] / 'examples'


def run(*args, fail=False):
    p = subprocess.run([exe, *args], cwd=root, capture_output=True, timeout=45)
    assert (p.returncode == 0) != fail, (args, p.stderr)
    if not fail:
        return json.loads(p.stdout)


def call(name, fail=False, **args):
    (root/'args.json').write_text(json.dumps(args))
    return run('call', 'voxelier_'+name, 'args.json', fail=fail)


def mesh():
    vertices = [(x,y,z) for z in [0,1] for y in [0,1] for x in [0,1]]
    quads = [[0,1,3,2],[4,5,7,6],[0,1,5,4],[2,3,7,6],[0,2,6,4],[1,3,7,5]]
    obj = ''.join('v %s %s %s\n'%p for p in vertices)
    obj += ''.join('f '+' '.join(str(x-8) for x in q)+'\n' for q in quads)
    (root/'cube.obj').write_text(obj)
    indices = [i for a,b,c,d in quads for i in (a,b,c,a,c,d)]
    raw = b''.join(struct.pack('<3f',*v) for v in vertices) + struct.pack('<36H',*indices)
    (root/'cube.bin').write_bytes(raw)
    doc = dict(asset={'version':'2.0'},buffers=[dict(byteLength=len(raw))],
               bufferViews=[dict(buffer=0,byteLength=96),dict(buffer=0,byteOffset=96,byteLength=72)],
               accessors=[dict(bufferView=0,componentType=5126,count=8,type='VEC3'),
                          dict(bufferView=1,componentType=5123,count=36,type='SCALAR')],
               meshes=[dict(primitives=[dict(attributes={'POSITION':0},indices=1,material=0)])],
               nodes=[dict(mesh=0)], scenes=[dict(nodes=[0])], scene=0,
               materials=[dict(pbrMetallicRoughness=dict(baseColorFactor=[1,0,0,1]))])
    js = json.dumps(doc).encode()
    js += b' '*(-len(js)%4)
    glb = struct.pack('<4sII',b'glTF',2,28+len(js)+len(raw))
    glb += struct.pack('<I4s',len(js),b'JSON')+js+struct.pack('<I4s',len(raw),b'BIN\0')+raw
    (root/'cube.glb').write_bytes(glb)
    doc['buffers'][0]['uri']='cube.bin'
    (root/'cube.gltf').write_text(json.dumps(doc))
    for ext in ('obj','gltf','glb'):
        for fill,count in [('solid',1000),('surface',488)]:
            stats = call('voxelize',source='cube.'+ext,output=ext+fill+'.vox',resolution=10,fill=fill)
            assert stats == {'size':[10,10,10],'voxels':count}, stats
    assert (root/'glbsolid.vox').read_bytes()==(root/'gltfsolid.vox').read_bytes()
    doc['nodes'][0]['scale']=[1,2,3]
    doc['buffers'][0]['uri']='data:application/octet-stream;base64,'+base64.b64encode(raw).decode()
    (root/'scaled.gltf').write_text(json.dumps(doc))
    assert run('voxelize','scaled.gltf','scaled.vox','30','solid')['size']==[10,30,20]
    doc['buffers'][0]['uri']='../outside.bin'
    (root/'bad.gltf').write_text(json.dumps(doc))
    run('voxelize','bad.gltf','bad.vox','10','surface',fail=True)
    (root/'bad.obj').write_text('v 0 0 0\nf 0 5 -1\n')
    run('voxelize','bad.obj','bad.vox','10','surface',fail=True)
    assert not (root/'bad.vox').exists()


def sculpt():
    def process(source, output, edits, **other):
        return call('process',source=source, output=output, program=dict(edits=edits,**other))['voxels']
    assert process('objsolid.vox','core.vox',[['erode',1,6]])==512
    assert process('objsolid.vox','smoothed.vox',[['select',4,4,4,4,4,4],['clear'],['smooth',1]])==1000
    assert process('objsolid.vox','ball.vox',[['clear'],['stroke',4,4,4,4,4,4,2,1]])==33
    for i in range(3):
        process('objsolid.vox',f'hill{i}.vox',[['clear'],['terrain',2,8,5,31+i//2,10],['texture',2,8,3,42]],
                palette=[['ramp',2,8,0x123456,0xaaffee]],colors=3)
    assert (root/'hill0.vox').read_bytes()==(root/'hill1.vox').read_bytes()!=(root/'hill2.vox').read_bytes()
    assert run('inspect','hill0.vox')['colors']<=3
    call('process',fail=True,source='ball.vox',output='bad.vox',program={'edits':[['erode',1,9]]})
    run('build',examples/'highlands.nut','high.vox')
    assert run('analyze','high.vox')['components']==1
    for name in ['tower','island','ranger','cart','rock','crystal']:
        scene=dict(size=[64]*3,layers=[dict(name='L')],parts={'p':dict(generator=name)},
                   instances={'a':dict(part='p',layer='L',at=[0]*3)})
        call('create',scene=scene,output=name+'.json')
        assert run('analyze',name+'.json')['components']==1,name


def animation():
    clip = json.loads((examples/'walk.json').read_text())
    assert call('animate',clip=clip,output='walk.vox')=={'fps':8,'frames':8}
    for i,y in [(0,10),(3,6),(7,0)]:
        run('extract','walk.vox',str(i),f'f{i}.vox')
        report=run('analyze',f'f{i}.vox')
        assert report['components']==1 and report['details'][0]['bounds'][0][1]==y,report
    if engine:
        call('sheet',clip=clip,view='iso',size=64,columns=3,output='atlas.png')
        data=(root/'atlas.png').read_bytes()
        assert struct.unpack_from('>IIBB',data,16)==(192,192,8,6)
        run('sheet',examples/'walk.json','bis.png','iso','64','3')
        assert data==(root/'bis.png').read_bytes()
    clip['tracks']['walker'][0][0]=2
    call('animate',clip=clip,output='bad.vox',fail=True)
    assert not (root/'bad.vox').exists()


with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    mesh()
    sculpt()
    animation()
