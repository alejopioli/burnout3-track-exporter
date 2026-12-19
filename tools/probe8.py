import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *
from b3vif import parse_packet

M = read(track_path('US', 'M1_V2', 'STREAMED.DAT'))

codes, ups = parse_packet(M, 0x1200)
pos = ups[0].floats()
uv = ups[1].floats()
col = ups[2].floats()

print('count', len(pos))
for i, (p, t, c) in enumerate(zip(pos, uv, col)):
    wraw = struct.unpack('<I', struct.pack('<f', p[3]))[0]
    flag = 'BREAK' if wraw == 0x8000 else '     '
    print(f'{i:3} {flag} pos=({p[0]:9.2f},{p[1]:8.2f},{p[2]:9.2f}) uv=({t[0]:6.2f},{t[1]:6.3f}) col={c[:3]}')

# count duplicates in a row
print()
print('W=0x8000 count', sum(1 for p in pos if struct.unpack('<I', struct.pack('<f', p[3]))[0] == 0x8000))
