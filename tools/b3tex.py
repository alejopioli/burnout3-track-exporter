"""PlayStation 2 GS texture decoding for Burnout 3 STATIC.DAT."""
import struct

# --- GS memory layout helpers -------------------------------------------------
# Standard GS block layout for PSMT4 / PSMCT16 (4x8 blocks of 8x8 pixels)
GSBLOCK4 = [
    0,  2,  8, 10,
    1,  3,  9, 11,
    4,  6, 12, 14,
    5,  7, 13, 15,
    16, 18, 24, 26,
    17, 19, 25, 27,
    20, 22, 28, 30,
    21, 23, 29, 31,
]
GSCOL_EVEN = [0, 1, 4, 5, 8, 9, 12, 13, 2, 3, 6, 7, 10, 11, 14, 15]
GSCOL_ODD = [8, 9, 12, 13, 0, 1, 4, 5, 10, 11, 14, 15, 2, 3, 6, 7]


def unswizzle8(pixels, w, h):
    """Unswizzle an 8bpp PSMT8 texture, returning one index per byte."""
    out = bytearray(w * h)
    for y in range(h):
        block_location = (y & ~0xF) * w
        position_y = (((y & ~3) >> 1) + (y & 1)) & 7
        swap = (((y + 2) >> 2) & 1) * 4
        for x in range(w):
            block_x = (x & ~0xF) * 2
            column_location = position_y * w * 2 + ((x + swap) & 7) * 4
            byte_number = ((y >> 1) & 1) + ((x >> 2) & 2)
            out[y * w + x] = pixels[block_location + block_x + column_location + byte_number]
    return out


def unswizzle4_expanded(pixels, w, h):
    """4bpp as stored by Burnout: nibble pairs, then 8-bit swizzle."""
    expanded = bytearray(w * h)
    for y in range(h):
        row = y * (w // 2)
        o = y * w
        for x in range(w // 2):
            b = pixels[row + x]
            expanded[o + 2 * x] = b & 0xF
            expanded[o + 2 * x + 1] = b >> 4
    return unswizzle8(expanded, w, h)


def unswizzle4_gs(pixels, w, h):
    """4bpp as a true PSMT4 texture (GS page/block/column layout)."""
    out = bytearray(w * h)
    for y in range(h):
        page_y = (y >> 7)
        py = y & 0x7F
        block_y = (py >> 4) * 4
        by = py & 0xF
        column = by >> 2
        cy = by & 3
        pattern = GSCOL_ODD if (((cy >> 1) ^ (column & 1)) != 0) else GSCOL_EVEN
        coloff = pattern[(cy & 1) * 8:]
        for x in range(w):
            px = x & 0x7F
            block = GSBLOCK4[(px >> 5) + block_y]
            cx = px & 0x1F
            nib = (cy >> 1) + (cx >> 3) * 2
            addr = ((page_y * ((w + 127) // 128) + (x >> 7)) * 8192 + block * 256
                    + column * 64 + coloff[cx & 7] * 4 + (nib >> 1))
            shift = (nib & 1) * 4
            if addr < len(pixels):
                out[y * w + x] = (pixels[addr] >> shift) & 0xF
    return out


def unswizzle_palette_csm1(colors):
    """CSM1 CLUT order: within each 32 entries the 8..23 halves are swapped."""
    out = [None] * len(colors)
    for i in range(0, len(colors), 32):
        block = colors[i:i + 32]
        if len(block) == 32:
            block = block[0:8] + block[16:24] + block[8:16] + block[24:32]
        out[i:i + len(block)] = block
    return out


# --- texture entry parsing ----------------------------------------------------
def read_palette(data, offset, count, csm1=False):
    """Read count RGBA palette entries (PS2 32-bit, alpha doubled)."""
    cols = []
    for i in range(count):
        o = offset + 4 * i
        r, g, b, a = data[o], data[o + 1], data[o + 2], data[o + 3]
        a = min(255, a * 2)
        cols.append((r, g, b, a))
    if csm1:
        cols = unswizzle_palette_csm1(cols)
    return cols


def decode_texture(static, tex_offset, mode='auto', csm1_4bpp=False):
    """Decode a PS2 texture entry. Returns dict with name/size/rgba."""
    def ptr(off, base):
        v = struct.unpack_from('<i', static, off)[0]
        return 0 if v == 0 else (base + v) & 0xFFFFFFFF

    bmp_off = ptr(tex_offset + 0x4, tex_offset)
    pal_off = ptr(tex_offset + 0x8, tex_offset)
    w = struct.unpack_from('<I', static, tex_offset + 0xC)[0]
    h = struct.unpack_from('<I', static, tex_offset + 0x10)[0]
    bd = struct.unpack_from('<I', static, tex_offset + 0x14)[0]
    pal_count = static[tex_offset + 0xA0]
    raw_name = static[tex_offset + 0xA8:tex_offset + 0xA8 + 64].split(b'\0')[0]
    name = raw_name.decode('ascii', 'replace')

    wpad = 16 if w < 16 else w
    hpad = 4 if h < 4 else h

    if bd == 4:
        if mode == 'gs':
            idx = unswizzle4_gs(static[bmp_off:bmp_off + (wpad * hpad) // 2], wpad, hpad)
        else:
            idx = unswizzle4_expanded(static[bmp_off:bmp_off + (wpad * hpad) // 2], wpad, hpad)
        pal = read_palette(static, pal_off, 16, csm1=csm1_4bpp)
    elif bd == 8:
        idx = unswizzle8(static[bmp_off:bmp_off + wpad * hpad], wpad, hpad)
        pal = read_palette(static, pal_off, 256, csm1=True)
    elif bd == 32:
        idx = None
        n = w * h
        pal = None
    else:
        raise ValueError(f'unsupported bpp {bd}')

    rgba = bytearray(w * h * 4)
    if idx is not None:
        ncol = len(pal)
        for y in range(h):
            row = y * wpad
            o = y * w
            for x in range(w):
                c = pal[idx[row + x] % ncol]
                p = (o + x) * 4
                rgba[p:p + 4] = bytes(c)
    else:
        src = bmp_off
        n = w * h
        for i in range(n):
            r, g, b, a = static[src + 4 * i:src + 4 * i + 4]
            p = i * 4
            rgba[p] = r
            rgba[p + 1] = g
            rgba[p + 2] = b
            rgba[p + 3] = min(255, a * 2)

    # strip padded columns/rows for small textures
    if wpad != w or hpad != h:
        tight = bytearray(w * h * 4)
        for y in range(h):
            tight[y * w * 4:(y + 1) * w * 4] = rgba[y * wpad * 4:(y * wpad + w) * 4]
        rgba = tight

    return {'name': name, 'width': w, 'height': h, 'bpp': bd, 'rgba': bytes(rgba),
            'pal_count': pal_count, 'offset': tex_offset}
