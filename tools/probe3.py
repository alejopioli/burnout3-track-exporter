import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *

S = read(track_path('US', 'M1_V2', 'STATIC.DAT'))
E = read(track_path('US', 'M1_V2', 'ENVIRO.DAT'))
print('static size', hex(len(S)), 'enviro size', hex(len(E)))

ver = u32(S, 0)
print('version', hex(ver), 'declared size', hex(u32(S, 4)))

def ptr(buf, off, base=0):
    v = struct.unpack_from('<i', buf, off)[0]
    if v == 0:
        return 0
    return (base + v) & 0xFFFFFFFF

texCount = u16(S, 0x16)
texArray = ptr(S, 0x18)
print('texCount', texCount, 'texArray', hex(texArray))

matOffset = ptr(S, 0x8)
matCount = u16(S, 0xC)
matAnimCount = u16(S, 0xE)
matAnimOffset = ptr(S, 0x10)
print('matOffset', hex(matOffset), 'matCount', matCount, 'matAnim', matAnimCount, hex(matAnimOffset))

for i in range(4):
    print('mdlCount[%d]' % i, u16(S, 0x1C + 2*i))
for i, name in enumerate(('backdrop','chevron','water','reflection')):
    print(name, 'grpTable', hex(ptr(S, 0x24 + 4*i)))

print('instCount', u16(S, 0x34), 'propCount', u16(S, 0x36),
      'instOffset', hex(ptr(S, 0x38)), 'propOffset', hex(ptr(S, 0x3A+2)))
print('propSpawns', u32(S, 0x44))
print('@0x54 raw', hexdump(S, 0x50, 0x30))

print('\n-- texture entries --')
for t in range(texCount):
    eo = ptr(S, texArray + 4*t)
    if not eo:
        print(t, 'null'); continue
    bmp = ptr(S, eo+4, eo)
    pal = ptr(S, eo+8, eo)
    w = u32(S, eo+0xC); h = u32(S, eo+0x10); bd = u32(S, eo+0x14)
    palCount = S[eo+0xA0]
    name = S[eo+0xA8:eo+0xA8+64].split(b'\0')[0].decode('ascii','replace')
    print(f'tex{t:3} @{eo:06X} bmp={bmp:06X} pal={pal:06X} {w}x{h} {bd}bpp pals={palCount} name={name!r}')
