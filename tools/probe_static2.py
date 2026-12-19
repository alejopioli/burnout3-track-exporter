import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *

S = read(track_path('US', 'M1_V2', 'STATIC.DAT'))
matCount = u16(S, 0x0C)

def i32(off):
    return struct.unpack_from('<i', S, off)[0]

def vif_ok(off):
    if off <= 0 or off + 6 > len(S):
        return False
    return struct.unpack_from('<H', S, off + 2)[0] == 0x6000 and 0 < u16(S, off) < 0x2000

def try_header(X, grp):
    if X + 0x10 > len(S):
        return None
    count = u32(S, X)
    if not (0 < count <= 64):
        return None
    rel_sub = i32(X + 4)
    sub = X + rel_sub if rel_sub else 0
    if not (0 < sub < len(S) - 0x40):
        return None
    rel_mat = i32(X + 8)
    mat = grp + rel_mat if rel_mat else 0
    if rel_mat and not (0 < mat < len(S) - 2 * count):
        return None
    if mat:
        vals = [u16(S, mat + 2 * i) for i in range(count)]
        if any(v >= matCount for v in vals):
            return None
    # validate submesh blocks: vif ptr at +0xC / +0x1C relative to block
    good = 0
    for i in range(min(count, 8)):
        b = sub + 0x40 * i
        if b + 0x40 > len(S):
            return None
        vs = b + i32(b + 0xC)
        vf = b + i32(b + 0x1C)
        if vif_ok(vs):
            good += 1
        if vf and vif_ok(vf):
            good += 1
    if good == 0:
        return None
    return dict(off=X, count=count, sub=sub, mat=mat,
                matvals=[u16(S, mat + 2 * i) for i in range(count)] if mat else [],
                vifs=good)

t = 0x561464
entries = []
for g in range(24):
    entries.append((u32(S, t + 8 * g), u32(S, t + 8 * g + 4)))

blk_prev = t
for g, (cnt, raw) in enumerate(entries):
    blk = t + raw
    nxt = t + entries[g + 1][1] if g + 1 < len(entries) else 0x69A470
    print(f'== group {g}: entryCount={cnt} raw={raw:06X} blk={blk:06X} next={nxt:06X} size={nxt-blk}')
    found = []
    for X in range(blk, min(nxt, blk + 0x2000), 4):
        r = try_header(X, t)
        if r:
            found.append(r)
    for r in found[:4]:
        print('   hdr @%06X count=%d sub=%06X mat=%06X mats=%s vifs=%d'
              % (r['off'], r['count'], r['sub'], r['mat'], r['matvals'][:8], r['vifs']))
    if not found:
        print('   no header found in first 0x2000 bytes')
