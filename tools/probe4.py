import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *

S = read(track_path('US', 'M1_V2', 'STATIC.DAT'))
M = read(track_path('US', 'M1_V2', 'STREAMED.DAT'))

def ptr(buf, off, base=0):
    if off + 4 > len(buf): return 0
    v = struct.unpack_from('<i', buf, off)[0]
    return 0 if v == 0 else (base + v) & 0xFFFFFFFF

unitCount = u16(S, 0x54)
unitOffset = ptr(S, 0x58)
print('unitCount', unitCount, 'unitOffset', hex(unitOffset))

for u in range(min(unitCount, 6)):
    eo = unitOffset + 0x10 * u
    subOff = ptr(S, eo, eo)
    lodOff = ptr(S, eo + 4, eo)
    subSize = u32(S, eo + 8)
    lodSize = u32(S, eo + 12)
    print(f'unit {u}: entry@{eo:06X} subOff={subOff:06X} lodOff={lodOff:06X} subSize={subSize} lodSize={lodSize}')
    if u == 0:
        print(' raw entry:', ' '.join(f'{b:02X}' for b in S[eo:eo+0x10]))
        print(' bytes at subOff-0x10:')
        print(hexdump(S, subOff - 0x10, 0x80))
        H = subOff + 0x10 + 0x40
        print(' model header H =', hex(H))
        print(hexdump(M, H - 0x50, 0x100))
