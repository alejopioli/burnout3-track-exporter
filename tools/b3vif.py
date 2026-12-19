"""PS2 VIF packet parsing for Burnout 3 .DAT files.

VIF code word layout (little endian, matching the PS2 SDK tVIF_CODE):
    u16 immediate
    u8  num
    u8  cmd
"""
import struct

NOP, STCYCL, STMASK, STEVMASK, STROW, STCOL = 0x00, 0x01, 0x02, 0x03, 0x04, 0x05
FLUSH, FLUSHRE, FLUSHA, MSCAL, MSCALF, MSCNT = 0x10, 0x11, 0x13, 0x14, 0x15, 0x17
MPG, DIRECT, DIRECTHL = 0x4A, 0x50, 0x51

# Commands with a fixed payload, in 16-byte words.  Burnout 3's packets carry
# STCYCL/STROW with no payload, so those two are treated as bare commands.
VIF_PAYLOAD_WORDS = {
    STMASK: 1, STEVMASK: 1, STCOL: 4,
    FLUSH: 1, FLUSHRE: 1, FLUSHA: 0, MSCAL: 1, MSCALF: 1, MSCNT: 0,
}

# unpack element formats: code -> (name, bytes per element, words per element)
UNPACK_FMT = {
    0x60: ('S32', 4, 1),
    0x61: ('S16', 2, 1),
    0x62: ('S8', 1, 1),
    0x64: ('V2-32', 8, 2),
    0x65: ('V2-16', 4, 1),
    0x66: ('V2-8', 2, 1),
    0x68: ('V3-32', 12, 3),
    0x69: ('V3-16', 6, 2),
    0x6A: ('V3-8', 3, 1),
    0x6C: ('V4-32', 16, 4),
    0x6D: ('V4-16', 8, 2),
    0x6E: ('V4-8', 4, 1),
    0x6F: ('V4-5', 2, 1),
}


class Unpack:
    def __init__(self, cmd, imm, num, data, offset):
        self.cmd = cmd
        self.imm = imm
        self.num = num
        self.data = data
        self.offset = offset
        self.fmt, self.size, self.words = UNPACK_FMT[cmd]

    def __repr__(self):
        return f'<UNPACK {self.fmt} num={self.num} @{self.offset:X}>'

    def floats(self):
        """Decode the element data to a list of tuples of floats."""
        out = []
        d = self.data
        if self.fmt == 'V4-32':
            for i in range(self.num):
                out.append(struct.unpack_from('<4f', d, i * 16))
        elif self.fmt == 'V3-32':
            for i in range(self.num):
                out.append(struct.unpack_from('<3f', d, i * 12))
        elif self.fmt == 'V2-32':
            for i in range(self.num):
                out.append(struct.unpack_from('<2f', d, i * 8))
        elif self.fmt == 'V2-16':
            for i in range(self.num):
                u, v = struct.unpack_from('<2h', d, i * 4)
                out.append((u / 4096.0, v / 4096.0))
        elif self.fmt == 'V4-16':
            for i in range(self.num):
                out.append(struct.unpack_from('<4h', d, i * 8))
        elif self.fmt == 'V3-16':
            for i in range(self.num):
                out.append(struct.unpack_from('<3h', d, i * 6))
        elif self.fmt == 'V4-8':
            for i in range(self.num):
                out.append(tuple(d[i * 4:i * 4 + 4]))
        elif self.fmt == 'V3-8':
            for i in range(self.num):
                out.append(tuple(d[i * 3:i * 3 + 3]))
        elif self.fmt == 'V2-8':
            for i in range(self.num):
                out.append(tuple(d[i * 2:i * 2 + 2]))
        return out


def parse_vif(data, start, end, errors=None, stats=None):
    """Parse VIF packet bytes in [start, end) and return (codes, unpacks).

    ``errors`` (a list) collects ``(offset, cmd)`` for opcodes that are not
    handled, instead of stopping silently.  ``stats`` (a dict) receives the
    offset where parsing stopped, so callers can check for truncation.
    """
    i = start
    codes = []
    unpacks = []
    while i + 4 <= end:
        imm = struct.unpack_from('<H', data, i)[0]
        num = data[i + 2]
        cmd = data[i + 3]
        codes.append((i, cmd, imm, num))
        i += 4
        if cmd in (NOP, STCYCL, STROW):
            continue
        if cmd in VIF_PAYLOAD_WORDS:
            payload = VIF_PAYLOAD_WORDS[cmd]
            if cmd == STCOL and imm == 0 and num == 0:
                # Burnout 3 emits a zero-immediate STCOL with no payload as a
                # separator before each UNPACK; consuming 16 bytes here
                # desyncs the stream, so treat it as payload-less.
                continue
            i += payload * 16
        elif cmd == DIRECT:
            i += (imm & 0xFFFF) * 16
        elif cmd == DIRECTHL:
            i += (imm & 0x7FFF) * 16
        elif 0x60 <= cmd <= 0x7F and cmd in UNPACK_FMT:
            # UNPACK payloads are transferred in 32-bit words, so the byte
            # size is rounded up: V3-8 with 67 elements is 201 bytes but the
            # stream advances 204, otherwise every following code desyncs.
            size = (UNPACK_FMT[cmd][1] * num + 3) & ~3
            unpacks.append(Unpack(cmd, imm, num, data[i:i + size], i))
            i += size
        else:
            # unknown code: stop to avoid desync
            if errors is not None:
                errors.append((i - 4, cmd))
            break
    if stats is not None:
        stats['end'] = i
    return codes, unpacks


def parse_packet(data, packet_offset):
    """Read a Burnout 3 VIF packet header (u16 qwc, u16 0x6000) and parse it."""
    qwc = struct.unpack_from('<H', data, packet_offset)[0]
    magic = struct.unpack_from('<H', data, packet_offset + 2)[0]
    if magic != 0x6000:
        raise ValueError(f'bad VIF magic {magic:04X} at {packet_offset:X}')
    size = 0xC + qwc * 0x10
    body_start = packet_offset + 4
    body_end = body_start + size
    return parse_vif(data, body_start, min(body_end, len(data)))
