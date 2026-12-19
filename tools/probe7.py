import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *
from b3vif import parse_packet

M = read(track_path('US', 'M1_V2', 'STREAMED.DAT'))

def ptr(buf, off, base=0):
    v = struct.unpack_from('<i', buf, off)[0]
    return 0 if v == 0 else (base + v) & 0xFFFFFFFF

H = 0x50
n = u32(M, H)
sub = ptr(M, H+4, H)
print(f'model subCount={n} subArray={sub:X}')

for i in [0, 1, 5, 20]:
    b = sub + 0x40 * i
    vs = ptr(M, b+0xC, b)
    vf = ptr(M, b+0x1C, b)
    print(f'\n=== submesh {i}: blk={b:X} vifStart={vs:X} vifFull={vf:X} ===')
    for label, off in (('start', vs), ('full', vf)):
        if not off:
            continue
        codes, ups = parse_packet(M, off)
        print(f' {label}: {len(codes)} codes')
        for c in codes:
            if c[1] not in (0,):
                print(f'   code @{c[0]:X} cmd={c[1]:02X} imm={c[2]:04X} num={c[3]}')
        for u in ups:
            vals = u.floats()
            sample = vals[:4]
            ws = [v[3] for v in vals if len(v) == 4]
            print(f'   UNPACK {u.fmt} num={u.num} data@{u.offset:X} sample={sample}')
            if u.fmt == 'V4-32':
                print('     W values set:', sorted(set(round(w, 6) for w in ws))[:8])
