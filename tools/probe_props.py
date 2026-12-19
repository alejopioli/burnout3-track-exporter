"""Probe STATIC.DAT prop/instance tables (PS2, version 0x27).

Mirrors EdnessP's plugin:
  * 0x34 u16 instCount, 0x36 u16 propCount
  * 0x38 ptr instOffset, 0x3C ptr propOffset
  * 0x40 u32 propSpawns
  * 0x44..0x50 misc pointers, propMatOffset at 0x48, propPtrOffset at 0x4C
  * per-unit instance placements live in STREAMED.DAT at lodOffset+0x10+0x88
  * prop model blocks are 0x50 bytes: slot pointers at +0x20/+0x24,
    two-sided material ids at +0x38
"""
import os
import struct
import sys

sys.path.insert(0, 'tools')
from b3track import Track, read_ptr

t = Track(os.environ.get('B3_TRACK', 'US/M1_V2'))
S = t.static
M = t.streamed

inst_count = struct.unpack_from('<H', S, 0x34)[0]
prop_count = struct.unpack_from('<H', S, 0x36)[0]
inst_offset = read_ptr(S, 0x38)
prop_offset = read_ptr(S, 0x3C)
prop_spawns = struct.unpack_from('<I', S, 0x40)[0]
prop_mat_offset = read_ptr(S, 0x48)
prop_ptr_offset = read_ptr(S, 0x4C)
print('static size 0x%X' % len(S))
print('instCount %d propCount %d propSpawns %d' % (inst_count, prop_count, prop_spawns))
print('instOffset 0x%X propOffset 0x%X propMatOffset 0x%X propPtrOffset 0x%X'
      % (inst_offset, prop_offset, prop_mat_offset, prop_ptr_offset))


def model_info(base, label):
    """Read the 0x50-byte prop model block at base."""
    slots = []
    for lod in range(3):
        off = base + 0x20 + 8 * lod
        vif_start = read_ptr(S, off, off)
        vif_full = read_ptr(S, off + 4, off + 4)
        slots.append((vif_start, vif_full))
    mats = [struct.unpack_from('<H', S, base + 0x38 + 2 * i)[0] for i in range(3)]
    names = []
    for mi in mats:
        if mi < len(t.materials) and t.materials[mi].texture:
            names.append(t.materials[mi].texture['name'])
        else:
            names.append('-')
    ok = 0
    for (a, b) in slots:
        for off in (a, b):
            if off and off + 4 <= len(S) and struct.unpack_from('<H', S, off + 2)[0] == 0x6000:
                ok += 1
    return mats, names, slots, ok


print('\nprop models:')
for i in range(prop_count):
    base = prop_offset + 0x50 * i
    if base + 0x50 > len(S):
        print('  %2d  <out of range>' % i)
        break
    mats, names, slots, ok = model_info(base, 'prop')
    print('  %3d base 0x%06X mats %s  %-22s packets ok %d  slots %s'
          % (i, base, mats, ','.join(n[:20] for n in names), ok,
             ','.join('%X' % a for (a, b) in slots)))

print('\ninstance models:')
for i in range(inst_count):
    base = inst_offset + 0x50 * i
    if base + 0x50 > len(S):
        print('  %2d  <out of range>' % i)
        break
    mats, names, slots, ok = model_info(base, 'inst')
    print('  %3d base 0x%06X mats %s  %-22s packets ok %d'
          % (i, base, mats, ','.join(n[:20] for n in names), ok))

# per-unit instance placements
print('\nunit instance tables (lod area):')
total_placements = 0
for (unit, sub_off, lod_off, sub_size, lod_size) in t.units:
    if not lod_size:
        continue
    inst_data = lod_off + 0x10 + 0x88
    if inst_data + 8 > len(M):
        print('  unit %3d lod 0x%X instData 0x%X <out of range>' % (unit.index, lod_off, inst_data))
        continue
    idx_off = read_ptr(M, inst_data, inst_data)
    ptr_off = read_ptr(M, inst_data + 4, inst_data)
    counts = [M[idx_off + i] for i in range(inst_count)]
    n = sum(counts)
    total_placements += n
    if n:
        print('  unit %3d instData 0x%06X idx 0x%06X ptr 0x%06X counts %s total %d'
              % (unit.index, inst_data, idx_off, ptr_off, counts, n))
print('instance placements total:', total_placements)

# per-unit prop lists
print('\nprop placements:')
total = 0
prop_num = 0
for (unit, *_r) in t.units:
    po = read_ptr(S, prop_ptr_offset + 4 * unit.index)
    if not po or po + prop_count > len(S):
        continue
    counts = [S[po + i] for i in range(prop_count)]
    n = sum(counts)
    if n:
        total += n
        print('  unit %3d list 0x%06X counts %s total %d' % (unit.index, po, counts, n))
    prop_num += n
print('prop placements total:', total, 'prop_num', prop_num)
