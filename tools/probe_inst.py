"""Probe instance models + placements in STATIC.DAT / STREAMED.DAT."""
import os
import struct
import sys

import numpy as np

sys.path.insert(0, 'tools')
from b3track import Track, read_ptr, u16

t = Track(os.environ.get('B3_TRACK', 'US/M1_V2'))
S, M = t.static, t.streamed
inst_count = u16(S, 0x34)
inst_offset = read_ptr(S, 0x38)
print('instCount', inst_count, 'instOffset 0x%X' % inst_offset)

for idx in (28, 46, 47, 59):
    base = inst_offset + 0x50 * idx
    mats = [u16(S, base + 0x38 + 2 * k) for k in range(3)]
    slot = base + 0x20
    a = read_ptr(S, slot, slot)
    b = read_ptr(S, slot + 4, slot + 4)
    print('\nmodel', idx, 'base 0x%X mats' % base, mats,
          'vifStart 0x%X vifFull 0x%X' % (a, b))
    for off in (a, b):
        if off:
            print('   @0x%X tag %04X' % (off, u16(S, off + 2)))
    subs = t._parse_model(S, base + 0x20 - 0x00, mat_list=[mats[0]])
    # _parse_model expects a model header, but prop model is different; use vif pair
    meshes = t._parse_vif_pair(S, a, b)
    verts = sum(len(m['pos']) for m in meshes)
    faces = sum(len(m['faces']) for m in meshes)
    print('   meshes %d verts %d faces %d' % (len(meshes), verts, faces))

print('\nplacements:')
tot = 0
for (unit, sub_off, lod_off, sub_size, lod_size) in t.units:
    if not lod_size:
        continue
    inst_data = lod_off + 0x10 + 0x88
    if inst_data + 8 > len(M):
        continue
    idx_off = read_ptr(M, inst_data, inst_data)
    ptr_off = read_ptr(M, inst_data + 4, inst_data)
    counts = [M[idx_off + i] for i in range(inst_count)]
    n = sum(counts)
    if not n:
        continue
    tot += n
    print('unit %3d idx 0x%X ptr 0x%X total %d palms %s' %
          (unit.index, idx_off, ptr_off, n,
           {k: counts[k] for k in (28, 46, 47, 59) if k < len(counts)}))
    for idx in range(inst_count):
        c = counts[idx]
        if not c:
            continue
        mat_off = read_ptr(M, ptr_off + 4 * idx, inst_data)
        rows = []
        for k in range(min(c, 2)):
            raw = struct.unpack_from('<16f', M, mat_off + 0x40 * k)
            rows.append(raw)
        if idx in (28, 46, 47, 59) or unit.index in (0, 1):
            print('   inst model %2d count %d matOff 0x%X' % (idx, c, mat_off))
            for r in rows:
                print('      ' + ' '.join('%8.3f' % v for v in r))
print('total placements', tot)
