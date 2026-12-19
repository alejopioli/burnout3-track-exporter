import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *

S = read(track_path('US', 'M1_V2', 'STATIC.DAT'))
M = read(track_path('US', 'M1_V2', 'STREAMED.DAT'))

def ptr(buf, off, base=0):
    v = struct.unpack_from('<i', buf, off)[0]
    return 0 if v == 0 else (base + v) & 0xFFFFFFFF

print('== submesh table at 0xC70 (unit0 model H=0x50, count=21) ==')
print(hexdump(M, 0xC70, 0x100))
print()
H = 0x50
n = u32(M, H)
sub = ptr(M, H+4, H)
print('subCount', n, 'subArray', hex(sub))
for i in range(min(n, 8)):
    b = sub + 0x40*i
    vs = ptr(M, b+0xC, b)
    vf = ptr(M, b+0x1C, b)
    print(f'sub{i}: blk@{b:06X} vifStart={vs:06X} vifFull={vf:06X}  '
          f'floats={[round(f32(M,b+j*4),2) for j in range(0xC)]}')
print()
print('== unit1 TrackData @0x30000 ==')
print(hexdump(M, 0x30000, 0x60))
print('unit1 model @0x30050:')
print(hexdump(M, 0x30050, 0x40))
print('unit1 subCount', u32(M, 0x30050), 'subPtr', hex(ptr(M, 0x30054, 0x30050)))
print()
print('== pvs area unit0 H+0x10 ==')
print(hexdump(M, 0x60, 0x60))
print('matIdx[0:20]', [u16(M, 0x74+2*i) for i in range(20)])
print('bytes 0x110..0x130:', ' '.join(f'{b:02X}' for b in M[0x110:0x130]))
