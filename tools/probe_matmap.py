import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *

S = read(track_path('US', 'M1_V2', 'STATIC.DAT'))
M = read(track_path('US', 'M1_V2', 'STREAMED.DAT'))

def ptr(buf, off, base=0):
    v = struct.unpack_from('<i', buf, off)[0]
    return 0 if v == 0 else (base + v) & 0xFFFFFFFF

unitCount = u16(S, 0x54)
table = ptr(S, 0x58)
print('unitCount', unitCount, 'table', hex(table))
MAXU = 83
for u in range(6):
    eo = table + 0x10 * u
    subOff = u32(S, eo)
    H = subOff + 0x50
    pvs = H + 0x10
    matCount = M[pvs + 1]
    matIdx = [u16(M, pvs + 0x14 + 2 * i) for i in range(matCount)]
    found = None
    for k in range(MAXU):
        b = pvs + 0xBA + 0xA9 * k
        if b + 3 + matCount > len(M):
            break
        if M[b] == u % 256 or M[b] == 0:
            if M[b] == 0:
                found = (k, list(M[b + 3:b + 3 + matCount]))
                break
    subCount = u32(M, H)
    print(f'unit {u}: H={H:X} subCount={subCount} matCount={matCount}')
    print('   matIdx', matIdx)
    if found:
        k, mdlIdx = found
        print(f'   block {k} mdlIdx={mdlIdx}')
        missing = [s for s in range(subCount) if s not in mdlIdx]
        print('   missing sub indices:', missing, ' max mdlIdx', max(mdlIdx) if mdlIdx else None)
        resolved = []
        for s in range(subCount):
            if s in mdlIdx:
                resolved.append(matIdx[mdlIdx.index(s)])
            else:
                resolved.append(None)
        print('   resolved materials:', resolved)
    else:
        print('   NO BLOCK WITH idx 0')
    print()
