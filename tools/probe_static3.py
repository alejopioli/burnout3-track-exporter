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
    return struct.unpack_from('<H', S, off + 2)[0] == 0x6000 and 0 < u16(S, off) < 0x8000

def score_header(X, grp):
    if X + 0x40 > len(S):
        return None
    count = u32(S, X)
    if not (0 < count <= 64):
        return None
    sub = X + i32(X + 4) if i32(X + 4) else 0
    if not (0 < sub < len(S) - 0x40 * count):
        return None
    mat = grp + i32(X + 8) if i32(X + 8) else 0
    if mat and not (0 < mat < len(S) - 2 * count):
        return None
    good = 0
    checked = 0
    for i in range(count):
        b = sub + 0x40 * i
        if b + 0x40 > len(S):
            return None
        vs = b + i32(b + 0xC)
        vf = b + i32(b + 0x1C)
        ok = False
        if vif_ok(vs):
            good += 1
            ok = True
        if vf and vif_ok(vf):
            good += 1
            ok = True
        checked += 1
    if good < checked:
        return None
    return dict(off=X, count=count, sub=sub, mat=mat,
                mats=[u16(S, mat + 2 * i) for i in range(count)] if mat else [],
                vifs=good)

for name, table, cnt_entries in (('chevron', 0x612980, 1), ('water', 0x605140, 2)):
    print('==', name)
    for g in range(cnt_entries):
        ecnt = u32(S, table + 8 * g)
        raw = u32(S, table + 8 * g + 4)
        blk = table + raw
        nxt = table + u32(S, table + 8 * (g + 1) + 4) if g + 1 < cnt_entries else blk + 0x20000
        print(f' group {g}: entryCount={ecnt} raw={raw:X} blk={blk:X} span={nxt-blk}')
        best = []
        for X in range(blk, min(nxt, blk + 0x4000), 4):
            r = score_header(X, table)
            if r:
                best.append(r)
        for r in best[:6]:
            print('   hdr @%X count=%d sub=%X mat=%X mats=%s' %
                  (r['off'], r['count'], r['sub'], r['mat'], r['mats'][:8]))
        print('   candidates:', len(best))
