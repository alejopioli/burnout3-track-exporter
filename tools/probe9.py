import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *

S = read(track_path('US', 'M1_V2', 'STATIC.DAT'))
# tex0 64x64 4bpp, palette at 0x1550 (16 entries); tex2 8bpp palette at 0x22030
for name, pal, n in (('tex0 4bpp', 0x1550, 16), ('tex2 8bpp', 0x22030, 256)):
    print(name, 'palette bytes:')
    for i in range(min(n, 8)):
        b = S[pal + 4*i: pal + 4*i + 4]
        print('  ', i, list(b))
    print('  alpha bytes set:', sorted(set(S[pal+3:pal+4*n:4]))[:10])
print()
print('tex0 bitmap first 32 bytes @0x850:')
print(hexdump(S, 0x850, 0x40))
