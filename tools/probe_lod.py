import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *
from b3vif import parse_packet
from b3track import strip_faces

M = read(track_path('US', 'M1_V2', 'STREAMED.DAT'))

def ptr(buf, off, base=0):
    v = struct.unpack_from('<i', buf, off)[0]
    return 0 if v == 0 else (base + v) & 0xFFFFFFFF

def bbox(pos):
    if not pos:
        return None
    xs = [p[0] for p in pos]; ys = [p[1] for p in pos]; zs = [p[2] for p in pos]
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))

H = 0x50
n = u32(M, H)
sub = ptr(M, H + 4, H)
for i in range(min(n, 8)):
    b = sub + 0x40 * i
    print('sub', i, 'raw header floats:', [round(f32(M, b + j * 4), 2) for j in range(8)])
    for label, off in (('start', ptr(M, b + 0xC, b)), ('full', ptr(M, b + 0x1C, b))):
        if not off:
            print('  ', label, 'none')
            continue
        codes, ups = parse_packet(M, off)
        pos = None
        for u in ups:
            if u.fmt == 'V4-32':
                pos = [(v[0], v[1], v[2]) for v in u.floats()]
                break
        if pos:
            w = [struct.unpack_from('<I', M, u.offset + 16 * k + 12)[0] for k in range(len(pos))]
            print('  ', label, 'verts', len(pos), 'tris', len(strip_faces(pos, w)),
                  'bbox', tuple(round(x, 1) for x in bbox(pos)))
        else:
            print('  ', label, 'no vertices')
