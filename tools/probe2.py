import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *

B = read(track_path('US', 'M1_V2', 'STREAMED.DAT'))

CMDS = {0x00:'NOP',0x01:'STCYCL',0x02:'STMASK',0x03:'STEVMASK',0x04:'STROW',0x05:'STCOL',
        0x4A:'MPG',0x50:'DIRECT',0x51:'DIRECTHL'}

def vif_codes(data, start, end):
    i = start
    out = []
    while i + 4 <= end:
        imm = u16(data, i); num = data[i+2]; cmd = data[i+3]
        name = CMDS.get(cmd)
        if name is None and 0x60 <= cmd <= 0x7F:
            name = 'UNPACK'
            # decode format from cmd
            tbl = {0x60:'S32',0x61:'S16',0x62:'S8',0x64:'V2-32',0x65:'V2-16',0x66:'V2-8',
                   0x68:'V3-32',0x69:'V3-16',0x6A:'V3-8',0x6C:'V4-32',0x6D:'V4-16',0x6E:'V4-8',
                   0x6F:'V4-5',0x70:'V4-4',0x71:'V4-5',0x72:'V2-5',0x73:'V2-5',0x74:'V4-4',0x75:'V3-5',0x76:'V3-5',0x77:'V3-4'}
            name = 'UNPACK ' + tbl.get(cmd, '?')
        out.append((i, imm, num, cmd, name))
        i += 4
        if cmd == 0x02 or cmd == 0x03: i += 4
        elif cmd == 0x05: i += 16
        elif cmd == 0x50: i += (imm) * 16
        elif 0x60 <= cmd <= 0x7F:
            # estimate data size
            fmt = cmd & 0x0F
            words = {0x0:1,0x1:1,0x2:1,0x4:2,0x5:1,0x6:1,0x8:3,0x9:2,0xA:1,0xC:4,0xD:2,0xE:1}.get(fmt,1)
            i += num * words * 4
    return out

print(hexdump(B, 0x1700, 0x60))
print()
print(hexdump(B, 0x1980, 0x70))
print()
for off,(pos,imm,num,cmd,name) in enumerate(vif_codes(B, 0x1204, 0x19D0)):
    print(f'{pos:06X}  imm={imm:04X} num={num:3d} cmd={cmd:02X}  {name}')
