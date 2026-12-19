import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *

M = read(track_path('US', 'M1_V2', 'STREAMED.DAT'))
H = 0x50
pvs = H + 0x10
base = pvs + 0xBA
print('base 0x%X' % base)
for k in range(17):
    o = base + 0xA9 * k
    print(f'block {k:2} @{o:06X}: unitIdx={M[o]:3}  unitRender={u16(M,o+1):5}  first mdlIdx={list(M[o+3:o+12])}')

print()
print('--- assumed mdlIdx array for whatever block starts with 0 ---')
for k in range(17):
    o = base + 0xA9 * k
    if M[o] == 0:
        idx = list(M[o+3:o+3+83])
        print('found block', k, 'at', hex(o))
        print('mdlIdx:', idx)
        print('non-FF:', [(i,v) for i,v in enumerate(idx) if v != 0xFF])
        break
