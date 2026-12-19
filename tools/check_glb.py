import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from b3track import resolve_track

arg = sys.argv[1] if len(sys.argv) > 1 else 'US/M1_V2'
path = arg
if not os.path.isfile(path):
    try:
        ref = resolve_track(arg)
    except LookupError:
        ref = None
    if ref is not None:
        path = os.path.join('out', ref.base, ref.base + '.glb')
    else:
        # also accept an output base such as US_M1_V2
        alt = os.path.join('out', arg, arg + '.glb')
        if os.path.isfile(alt):
            path = alt
if not os.path.isfile(path):
    sys.exit('no such GLB: %s' % path)
print('checking', path)
data = open(path, 'rb').read()
magic, ver, total = struct.unpack_from('<4sII', data, 0)
print('magic', magic, 'version', ver, 'declared', total, 'actual', len(data))
assert magic == b'glTF' and total == len(data)
off = 12
chunks = []
while off < len(data):
    clen, ctype = struct.unpack_from('<II', data, off)
    chunks.append((ctype, clen, off + 8))
    off += 8 + clen
print('chunks', [(hex(t), l) for t, l, _ in chunks])
assert chunks[0][0] == 0x4E4F534A and chunks[1][0] == 0x004E4942
gltf = json.loads(data[chunks[0][2]:chunks[0][2] + chunks[0][1]].decode('utf-8'))
bindata = data[chunks[1][2]:chunks[1][2] + chunks[1][1]]
print('nodes', len(gltf['nodes']), 'meshes', len(gltf['meshes']),
      'materials', len(gltf['materials']), 'images', len(gltf.get('images', [])),
      'textures', len(gltf.get('textures', [])))
print('buffer declared', gltf['buffers'][0]['byteLength'], 'bin chunk', len(bindata))
assert gltf['buffers'][0]['byteLength'] <= len(bindata)

acc = gltf['accessors']
views = gltf['bufferViews']
for v in views:
    assert v['byteOffset'] + v['byteLength'] <= len(bindata), v

comps = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
types = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}
maxidx = 0
total_tris = 0
total_lines = 0
for prim in gltf['meshes'][0]['primitives']:
    p = prim['attributes']['POSITION']
    n = acc[p]['count']
    iv = prim['indices']
    icount = acc[iv]['count']
    mode = prim.get('mode', 4)
    per_prim = 2 if mode == 1 else 3
    assert icount % per_prim == 0, (mode, icount)
    view = views[acc[iv]['bufferView']]
    stride = comps[acc[iv]['componentType']] * types[acc[iv]['type']]
    assert view['byteLength'] == acc[iv]['count'] * stride, (view, acc[iv])
    idx = struct.unpack_from('<%dI' % icount, bindata, view['byteOffset'])
    assert max(idx) < n, (max(idx), n)
    maxidx = max(maxidx, max(idx))
    if mode == 1:
        total_lines += icount // 2
    else:
        total_tris += icount // 3
print('max index', maxidx, 'total triangles', total_tris,
      'total line segments', total_lines)
print('OK')
