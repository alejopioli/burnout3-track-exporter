import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *

S = read(track_path('US', 'M1_V2', 'STATIC.DAT'))

def ptr(off, base=0):
    v = struct.unpack_from('<i', S, off)[0]
    return 0 if v == 0 else (base + v) & 0xFFFFFFFF

texCount = u16(S, 0x16)
texArray = ptr(0x18)
texName = {}
for i in range(texCount):
    eo = ptr(texArray + 4 * i)
    texName[eo] = S[eo + 0xA8:eo + 0xA8 + 64].split(b'\0')[0].decode('ascii', 'replace')

matOffset = ptr(0x8)
matCount = u16(S, 0xC)
print('matCount', matCount, 'matOffset', hex(matOffset))

types = {}
missing = 0
for idx in range(matCount):
    mo = matOffset + 0x28 * idx
    matType = u32(S, mo)
    texPtr = struct.unpack_from('<i', S, mo + 0xC)[0]
    name = None
    texOff = 0
    if texPtr:
        tpo = (mo + texPtr) & 0xFFFFFFFF
        texOff = ptr(tpo, mo)
        name = texName.get(texOff)
        if not name:
            missing += 1
    info = u16(S, mo + 0x24)
    types[matType] = types.get(matType, 0) + 1
    if idx < 12:
        print(f'mat {idx:3} @{mo:06X} type={matType} texOff={texOff:06X} twoSided={bool(info&0x20)} '
              f'info=0x{info:04X} name={name}')

print('types', types, 'unresolved textures', missing)
