"""Shared helpers for Burnout 3 file analysis."""
import struct, os

#: Repository root (the folder that contains ``tools/`` and ``TRACKS/``).
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(path):
    with open(path, 'rb') as f:
        return f.read()


def track_path(region, track, filename):
    """Path to a file inside ``TRACKS/<region>/<track>/``."""
    return os.path.join(PROJECT_ROOT, 'TRACKS', region, track, filename)

def hexdump(buf, start=0, length=256, base=0):
    out = []
    end = min(len(buf), start + length)
    for i in range(start, end, 16):
        chunk = buf[i:min(i + 16, end)]
        hx = ' '.join(f'{b:02X}' for b in chunk)
        asc = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
        out.append(f'{base + i:08X}  {hx:<48}  {asc}')
    return '\n'.join(out)

def f32(buf, off):
    return struct.unpack_from('<f', buf, off)[0]

def u32(buf, off):
    return struct.unpack_from('<I', buf, off)[0]

def u16(buf, off):
    return struct.unpack_from('<H', buf, off)[0]

def s16(buf, off):
    return struct.unpack_from('<h', buf, off)[0]

def find_all(buf, pattern):
    hits = []
    start = 0
    while True:
        i = buf.find(pattern, start)
        if i < 0:
            return hits
        hits.append(i)
        start = i + 1

def print_table(title, rows):
    print(f'\n== {title} ==')
    for r in rows:
        print(r)
