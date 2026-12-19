import sys, struct, os
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *

B = read(track_path('US', 'M1_V2', 'STREAMED.DAT'))
print('size', hex(len(B)))

# vifStart candidate at 0x1200 per header guess: u16 count, u16 0x6000
for off in (0x1200, 0x1A00):
    n = u16(B, off); magic = u16(B, off+2)
    print(f'@{off:06X}: count={n} magic={magic:04X} -> end={off+4+0xC+n*0x10:06X}')

print()
print(hexdump(B, 0x11A0, 0x90))
print()
print('--- scan first row violation after 0x1220 ---')
rows = []
for i in range(0x1220, 0x1A00, 16):
    w = u32(B, i+12)
    rows.append(w)
# find where W not in {0, 0x8000}
for k, w in enumerate(rows):
    if w not in (0, 0x8000):
        print('first W violation at', hex(0x1220+16*k), 'w=', hex(w))
        break
else:
    print('all rows have W in {0,0x8000}; count=', len(rows))
print(hexdump(B, 0x1900, 0x140))
