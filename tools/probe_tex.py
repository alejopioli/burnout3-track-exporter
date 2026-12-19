import sys, os, struct
sys.path.insert(0, os.path.dirname(__file__))
from b3util import *
from b3tex import decode_texture
from PIL import Image

S = read(track_path('US', 'M1_V2', 'STATIC.DAT'))

def ptr(off, base=0):
    v = struct.unpack_from('<i', S, off)[0]
    return 0 if v == 0 else (base + v) & 0xFFFFFFFF

texCount = u16(S, 0x16)
texArray = ptr(0x18)
ents = [ptr(texArray + 4 * i) for i in range(texCount)]

os.makedirs('out/textures', exist_ok=True)
pick = [0, 2, 16, 261, 267, 320, 8, 92, 150, 195, 302, 148]
sheet = []
for i in pick:
    for mode in ('expand', 'gs'):
        info = decode_texture(S, ents[i], mode=mode)
        im = Image.frombytes('RGBA', (info['width'], info['height']), info['rgba'])
        fn = f"out/textures/tex{i:03}_{info['name'][:24]}_{mode}.png"
        im.save(fn)
        print(fn, info['width'], info['height'], info['bpp'], 'bpp')
        if mode == 'expand':
            sheet.append((i, info['name'], im))

# contact sheet with labels
from PIL import ImageDraw
cell = 256
cols = 4
rows = (len(sheet) + cols - 1) // cols
out = Image.new('RGB', (cell * cols, (cell + 18) * rows), (30, 30, 30))
d = ImageDraw.Draw(out)
for k, (i, name, im) in enumerate(sheet):
    cx, cy = (k % cols) * cell, (k // cols) * (cell + 18)
    prev = im.convert('RGB')
    prev.thumbnail((cell, cell))
    out.paste(prev, (cx + (cell - prev.width) // 2, cy + (cell - prev.height) // 2))
    d.text((cx + 4, cy + cell + 3), f'{i} {name[:30]}', fill=(255, 255, 255))
out.save('out/textures/_sheet.png')
print('sheet saved')
