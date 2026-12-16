"""Regression coverage for reference, style, CSG reflection, rig and feedback."""
from pathlib import Path
import json
import struct
import subprocess
import sys
import tempfile
import zlib

cli = Path(sys.argv[1]).resolve()
engine = sys.argv[2].lower() in ('on', '1', 'yes', 'true')
examples = Path(__file__).resolve().parents[1] / 'examples'


def run(*args, fail=False):
    p = subprocess.run([cli, *args], cwd=root, capture_output=True, timeout=60)
    assert (p.returncode == 0) != fail, (args, p.stderr)
    if not fail:
        return json.loads(p.stdout)


def chunk(tag, payload):
    return struct.pack('>I', len(payload)) + tag + payload + struct.pack('>I', zlib.crc32(tag + payload))


def fixture():
    # Opaque square with transparent padding and two luminance levels.
    header = struct.pack('>IIBBBBB', 7, 7, 8, 6, 0, 0, 0)
    rows = bytearray()
    for y in range(7):
        rows.append(0)
        for x in range(7):
            value = 255 if x < 3 else 0
            rows.extend([value]*3 + [255 if 1 <= x <= 5 and 1 <= y <= 5 else 0])
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
    (root/'square.png').write_bytes(png+chunk(b'IDAT', zlib.compress(rows))+chunk(b'IEND', b''))
    for mode in ('flat', 'round', 'relief'):
        result = run('reference','square.png',mode+'.vox','5','5',mode,'2')
        assert result['size']==[5,5,5]
        if mode=='flat':
            assert result['voxels']==125
        elif mode=='relief':
            assert result['voxels']==65
        else:
            assert 25 < result['voxels'] < 125
    run('reference','square.png','oversize.vox','256','256','flat','8',fail=True)
    assert not (root/'oversize.vox').exists()
    run('reference','square.png','flat.vox','5','5','flat','2',fail=True)
    run('autorig','flat.vox','bad.json',fail=True)


def modeling():
    (root/'mask.nut').write_text(
        'size(10,10,10);color(1,0x202020);select(1,1,1,8,8,8);symmetry(7);'
        'box(2,2,2,2,2,2,1);mode(INTERSECT);box(2,2,2,2,2,2,1);'
        'mode(UNION);symmetry(0);all();box(0,0,0,0,0,0,1);')
    assert run('build','mask.nut','mask.vox')['voxels']==9
    bad=run('score','mask.vox')
    assert bad['score'] < 50 and bad['singletons']==9 and bad['floating']==8
    run('build',examples/'moth.nut','moth.vox')
    good=run('score','moth.vox')
    assert good['components']==1 and good['symmetryX']==1 and good['score']>bad['score']
    for style in ['auto','lagoon','forest','ember','frost','orchid','square.png']:
        name=style.split('.')[0]+'.vox'
        stats=run('style','moth.vox',name,style)
        assert stats['changed'] and run('inspect',name)['voxels']==good['voxels']
    run('style','moth.vox','bad.vox','typo',fail=True)
    run('build',examples/'scout.nut','scout.vox')
    rig=run('autorig','scout.vox','rig.json')['rig']
    assert len(rig)==6 and rig[1]['keys'][1][1]==-rig[2]['keys'][1][1]
    assert run('game','scout.vox','auto.glb','0','rig.json')['joints']==6
    if engine:
        run('sprite','moth.vox','front.png','front','128')
        run('reference','front.png','rebuilt.vox','64','14','round','16')
        run('style','rebuilt.vox','lilac.vox','orchid')
        report=run('refine','lilac.vox','final.vox','three-quarter','3')
        assert report['after']['score']>report['before']['score']
        assert report['trials'] and len(report['trials'])<=9
        assert run('inspect','lilac.vox')['voxels']==run('inspect','final.vox')['voxels']


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    fixture()
    modeling()
