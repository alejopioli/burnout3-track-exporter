"""Scan every submesh VIF packet and report anything that truncates parsing."""
import collections
import os
import struct
import sys

sys.path.insert(0, 'tools')
from b3track import Track, read_ptr
from b3vif import parse_vif

t = Track(os.environ.get('B3_TRACK', 'US/M1_V2'))

errors = []
unknown = collections.Counter()
bad_magic = 0
packets = 0


def walk(buf, H, tag):
    global bad_magic, packets
    sub_count = struct.unpack_from('<I', buf, H)[0]
    if not (0 < sub_count <= 128):
        return
    sub_array = read_ptr(buf, H + 4, H)
    if not sub_array:
        return
    for i in range(sub_count):
        b = sub_array + 0x40 * i
        for off in (read_ptr(buf, b + 0xC, b), read_ptr(buf, b + 0x1C, b)):
            if not off or off + 4 > len(buf):
                continue
            qwc = struct.unpack_from('<H', buf, off)[0]
            magic = struct.unpack_from('<H', buf, off + 2)[0]
            if magic != 0x6000:
                bad_magic += 1
                continue
            packets += 1
            body = off + 4
            end = min(body + 0xC + qwc * 0x10, len(buf))
            found = []
            st = {}
            parse_vif(buf, body, end, found, st)
            for (_o, cmd) in found:
                unknown[(tag, cmd)] += 1
            if not found and st.get('end', end) < end - 3:
                unknown[(tag, 'short')] += 1


for (unit, sub_off, lod_off, sub_size, lod_size) in t.units:
    walk(t.streamed, sub_off + 0x50, 'unit')

S = t.static
for ki, kind in enumerate(('backdrop', 'chevron', 'water', 'reflection')):
    count = struct.unpack_from('<H', S, 0x1C + 2 * ki)[0]
    if not count:
        continue
    table = read_ptr(S, 0x24 + 4 * ki)
    for g in range(count):
        go = table + 8 * g
        model_count = struct.unpack_from('<I', S, go)[0] & 0xFFFF
        first = go + struct.unpack_from('<I', S, go + 4)[0]
        for m in range(model_count):
            walk(S, first + 0x40 + 0x50 * m, 'static')

print('packets parsed:', packets, ' bad magic:', bad_magic)
print('packets with unhandled opcodes:', sum(unknown.values()), 'of', packets)
for k, v in unknown.most_common(25):
    print('   ', k[0], hex(k[1]), v)
