"""Headless renderer smoke tests. No external image libraries required."""
import binascii
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

cli, example, device = sys.argv[1:]
def run(*args, fail=False):
    result = subprocess.run([cli, *args], capture_output=True, timeout=45)
    if (result.returncode == 0) == fail:
        raise RuntimeError((args, result.stderr))
    return result.stdout

def png(path, edge):
    data = path.read_bytes()
    assert data.startswith(b'\x89PNG\r\n\x1a\n')
    pos, packed = 8, bytearray()
    while pos < len(data):
        n, tag = struct.unpack_from('>I4s', data, pos)
        payload = data[pos+8:pos+8+n]
        assert binascii.crc32(tag + payload) == struct.unpack_from('>I', data, pos+8+n)[0]
        pos += 12 + n
        if tag == b'IHDR':
            assert struct.unpack('>IIBBBBB', payload) == (edge,edge,8,2,0,0,0)
        elif tag == b'IDAT':
            packed.extend(payload)
    assert tag == b'IEND' and pos == len(data)
    raw = zlib.decompress(packed)
    assert len(raw) == edge * (3*edge+1)
    assert len(set(raw)) > 25, "unexpectedly flat render"
    return data

with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    model = root / 'materials.vox'
    run('build', example, model)
    base = ['render', model, '--device', device, '--size', '65', '--samples', '5']
    run(*base, '--views', 'iso,front,top', '--output', root/'view.png')
    images = [png(root/f'view-{name}.png',65) for name in ['iso','front','top']]
    assert len(set(images)) == 3
    run(*base, '--output', root/'repeat.png')
    assert png(root/'repeat.png',65) == images[0]
    run(*base, '--renderer','pathtrace','--sun','0','--sky','0','--bloom','0',
        '--denoise','off','--output',root/'emission.png')
    assert png(root/'emission.png',65) != images[0]
    for key, value in [('--fog','0.04'),('--azimuth','120'),('--warmth','0.75')]:
        path = root / (key+'.png')
        run(*base,key,value,'--output',path)
        assert png(path,65) != images[0],key
    run(*base,'--output',root/'repeat.png',fail=True)
    for key,value in [('--views','front,bogus'),('--samples','0'),('--size','-1'),('--sky','nan')]:
        run(*base,key,value,'--output',root/'bad.png',fail=True)
    assert not list(root.glob('bad*.png'))
