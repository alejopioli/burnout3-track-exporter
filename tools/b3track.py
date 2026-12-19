"""Burnout 3 (PS2) track geometry/texture extraction.

Parses STATIC.DAT (textures, materials, unit table, static groups) and
STREAMED.DAT (per-unit VIF mesh data) into plain Python structures.

Layout notes (PS2, static version 0x27):

* Unit table entries (0x10 bytes) hold streamed-file offsets for the sub and
  LOD data.  A unit's model header sits at ``subOffset + 0x10 + 0x40``.
* A model header is ``u32 submeshCount, ptr submeshArray, ptr matIdxArray``.
  When the matIdx pointer is null the submesh -> material mapping comes from
  per-unit "render" blocks inside the PVS section.
* Static groups (backdrop/chevron/water/reflection) contain several models in
  STATIC.DAT itself.  Their VIF packets live in STATIC.DAT, not STREAMED.DAT.
"""
import os
import re
import struct
from collections import namedtuple

from b3util import read, u16, u32
from b3tex import decode_texture
from b3vif import parse_packet

MAX_UNITS_PER_MODEL = 83   # size of the per-unit material index arrays

#: Root of the ripped game data: ``TRACKS/<REGION>/<TRACK>/STATIC.DAT``.
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACKS_ROOT = os.path.join(PROJECT_ROOT, 'TRACKS')


class TrackRef(namedtuple('TrackRef', 'path region name')):
    """Location of one track folder on disk."""

    @property
    def label(self):
        """``REGION/TRACK`` (or just ``TRACK`` for a folder outside TRACKS)."""
        return '%s/%s' % (self.region, self.name) if self.region else self.name

    @property
    def base(self):
        """Filesystem-safe, region-qualified name such as ``US_M1_V2``."""
        return '%s_%s' % (self.region, self.name) if self.region else self.name

    def __str__(self):
        return self.label


def _is_track_dir(path):
    return (os.path.isfile(os.path.join(path, 'STATIC.DAT'))
            and os.path.isfile(os.path.join(path, 'STREAMED.DAT')))


def _child(parent, name):
    """Return the on-disk name of *parent*'s child matching *name*, if any."""
    try:
        entries = sorted(os.listdir(parent))
    except OSError:
        return None
    lowered = name.lower()
    for entry in entries:
        if entry.lower() == lowered and os.path.isdir(os.path.join(parent, entry)):
            return entry
    return None


def available_tracks(root=None):
    """Map ``{region: [track, ...]}`` for the tracks found under *root*."""
    root = os.path.abspath(root or TRACKS_ROOT)
    found = {}
    try:
        regions = sorted(os.listdir(root))
    except OSError:
        return found
    for region in regions:
        rpath = os.path.join(root, region)
        if not os.path.isdir(rpath):
            continue
        tracks = [t for t in sorted(os.listdir(rpath))
                  if _is_track_dir(os.path.join(rpath, t))]
        if tracks:
            found[region] = tracks
    return found


def resolve_track(spec, root=None):
    """Resolve a track spec to a :class:`TrackRef`.

    Accepted forms:

    * ``REGION/TRACK`` -- e.g. ``US/M1_V2`` (always unambiguous),
    * a bare track name such as ``M1_V2`` -- only when one region has it,
    * a path to the folder itself (absolute or relative, quotes allowed).

    Raises :class:`LookupError` with the available tracks when nothing matches.
    """
    root = os.path.abspath(root or TRACKS_ROOT)
    raw = str(spec).strip().strip('"\'').strip().rstrip('/\\')
    if not raw:
        raise LookupError('no track given (expected REGION/TRACK, e.g. US/M1_V2)')

    # 1) a folder path
    if os.path.isdir(raw) and _is_track_dir(raw):
        path = os.path.abspath(raw)
        parent = os.path.dirname(path)
        region = os.path.basename(parent) if os.path.dirname(parent) == root else None
        return TrackRef(path, region, os.path.basename(path))

    # 2) REGION/TRACK
    parts = [p for p in re.split(r'[\\/]+', raw) if p]
    if len(parts) == 2 and not os.path.isabs(raw):
        region = _child(root, parts[0])
        if region:
            name = _child(os.path.join(root, region), parts[1])
            if name and _is_track_dir(os.path.join(root, region, name)):
                return TrackRef(os.path.join(root, region, name), region, name)

    # 3) bare name, as long as only one region has it
    if len(parts) == 1:
        hits = []
        for region in available_tracks(root):
            name = _child(os.path.join(root, region), parts[0])
            if name and _is_track_dir(os.path.join(root, region, name)):
                hits.append(TrackRef(os.path.join(root, region, name), region, name))
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise LookupError(
                'track %r exists in %d regions (%s); use REGION/TRACK'
                % (parts[0], len(hits), ', '.join(h.label for h in hits)))

    # 4) explain what is available
    tracks = available_tracks(root)
    listing = '; '.join('%s: %s' % (region, ', '.join(names))
                        for region, names in tracks.items())
    raise LookupError('track %r not found under %s%s'
                      % (spec, root,
                         ('\navailable -- ' + listing) if listing else ''))


def read_ptr(data, off, base=0):
    v = struct.unpack_from('<i', data, off)[0]
    return 0 if v == 0 else (base + v) & 0xFFFFFFFF


def wraw(v):
    return struct.unpack('<I', struct.pack('<f', v))[0]


class Material:
    __slots__ = ('index', 'type', 'texture', 'two_sided', 'alpha', 'alpha_flag',
                 'blend_flag', 'info', 'name')

    def __init__(self):
        self.index = 0
        self.type = 0
        self.texture = None
        self.two_sided = False
        self.alpha = 0
        self.alpha_flag = 0
        self.blend_flag = 0
        self.info = 0
        self.name = ''

    @property
    def uses_alpha(self):
        """True when the game honours the texture's alpha channel.

        The low byte of the material alpha dword is the game's own switch:
        ``0x0D`` materials are drawn with texture transparency (fences,
        foliage, decals, signs, glass, soft shadows), everything else is
        opaque even when the texture carries an alpha channel (most building,
        road and terrain textures do).  Line (type 3) and water (type 6)
        materials never use it.
        """
        return self.type not in (2, 3, 6) and self.alpha_flag == 0x0D


class SubMesh:
    __slots__ = ('index', 'material', 'meshes', 'batch')

    def __init__(self):
        self.index = 0
        self.material = 0
        self.meshes = []   # dicts: pos [(x,y,z)], uv [(u,v)], col [(r,g,b)], faces
        self.batch = 0


class Unit:
    __slots__ = ('index', 'submeshes', 'name')

    def __init__(self):
        self.index = 0
        self.submeshes = []
        self.name = ''


class PlacedMesh:
    """A prop/instance model with its world transform applied."""

    __slots__ = ('index', 'material', 'meshes', 'batch', 'name')

    def __init__(self):
        self.index = 0
        self.material = 0
        self.meshes = []
        self.batch = 0
        self.name = ''


class Track:
    def __init__(self, folder):
        ref = resolve_track(folder)
        self.path = ref.path       # absolute folder holding STATIC.DAT
        self.region = ref.region   # 'US' / 'EU' / 'AS', or None outside TRACKS
        self.name = ref.name
        self.folder = ref.name     # kept for older scripts
        self.static = read(os.path.join(self.path, 'STATIC.DAT'))
        self.streamed = read(os.path.join(self.path, 'STREAMED.DAT'))
        self.version = u32(self.static, 0)
        self.textures = {}       # texture entry offset -> dict
        self.texture_order = []
        self.materials = []
        self.units = []          # (Unit, subOffset, lodOffset, subSize, lodSize)
        self.static_groups = []  # (kind, group index, [SubMesh])
        self.instance_models = []  # [SubMesh] prop/instance models from STATIC.DAT
        self.prop_models = []      # [SubMesh] old-style prop models
        self.instances = []        # (model idx, 16-float matrix, name)
        self.props = []            # (model idx, 16-float matrix, name)
        self.skipped_placements = 0  # placements dropped as off-world strays
        self._parse_textures()
        self._parse_materials()
        self._parse_units()
        self._parse_static_groups()
        self._parse_props_instances()

    # ---------------------------------------------------------------- textures
    def _parse_textures(self):
        S = self.static
        count = u16(S, 0x16)
        array = read_ptr(S, 0x18)
        for i in range(count):
            off = read_ptr(S, array + 4 * i)
            if not off:
                continue
            info = decode_texture(S, off)
            info['id'] = i
            info['tex_offset'] = off
            self.textures[off] = info
            self.texture_order.append(info)

    # --------------------------------------------------------------- materials
    def _parse_materials(self):
        S = self.static
        base = read_ptr(S, 0x8)
        count = u16(S, 0xC)
        for i in range(count):
            mo = base + 0x28 * i
            m = Material()
            m.index = i
            m.type = u32(S, mo)
            tex_ptr = struct.unpack_from('<i', S, mo + 0xC)[0]
            if tex_ptr:
                tpo = (mo + tex_ptr) & 0xFFFFFFFF
                tex_off = read_ptr(S, tpo, mo)
                m.texture = self.textures.get(tex_off)
            m.alpha = u32(S, mo + 0x20)
            m.alpha_flag = S[mo + 0x20]      # 0x0D = texture alpha honoured
            m.blend_flag = S[mo + 0x26]      # 0x44 = soft blend, 0x64 = cut-out
            m.info = u16(S, mo + 0x24)
            m.two_sided = bool(m.info & 0x20) or m.type in (4, 5)
            m.name = 'material_%03d' % i
            self.materials.append(m)

    # ------------------------------------------------------------------- units
    def _parse_units(self):
        S = self.static
        count = u16(S, 0x54)
        table = read_ptr(S, 0x58)
        for u in range(count):
            eo = table + 0x10 * u
            sub_off = u32(S, eo)
            lod_off = u32(S, eo + 4)
            sub_size = u32(S, eo + 8)
            lod_size = u32(S, eo + 12)
            unit = Unit()
            unit.index = u
            unit.name = 'unit_%03d' % u
            try:
                unit.submeshes = self._parse_model(
                    self.streamed, sub_off + 0x50, streamed_map=True)
            except Exception as exc:
                print('  ! unit %d failed: %s' % (u, exc))
            self.units.append((unit, sub_off, lod_off, sub_size, lod_size))

    def _material_map(self, H, sub_count):
        """Resolve streamed submesh -> material index via the PVS render blocks."""
        M = self.streamed
        pvs = H + 0x10
        mat_count = M[pvs + 1] if self.version <= 0x32 else M[pvs]
        if not mat_count:
            return [0] * sub_count
        mat_idx = [u16(M, pvs + 0x14 + 2 * i) for i in range(mat_count)]
        # Version 0x27 uses 0xBA; newer versions move this table.
        if self.version <= 0x27:
            renders = pvs + 0xBA
        elif self.version <= 0x32:
            renders = pvs + 0xC3
        else:
            renders = pvs + 0xD0
        mdvidx = None
        for k in range(MAX_UNITS_PER_MODEL):
            b = renders + 0xA9 * k
            if b + 3 + mat_count > len(M):
                break
            if M[b] == 0:                      # this block belongs to the unit
                mdvidx = M[b + 3:b + 3 + mat_count]
                break
        if mdvidx is None:
            return [mat_idx[i] if i < len(mat_idx) else 0 for i in range(sub_count)]
        out = []
        for sub in range(sub_count):
            try:
                out.append(mat_idx[list(mdvidx).index(sub)])
            except ValueError:
                out.append(mat_idx[sub] if sub < len(mat_idx) else 0)
        return out

    def _parse_model(self, buf, H, mat_list=None, streamed_map=False):
        if H + 0x40 > len(buf):
            return []
        sub_count = u32(buf, H)
        if not (0 < sub_count <= 128):
            return []
        sub_array = read_ptr(buf, H + 4, H)
        if not sub_array:
            return []
        if streamed_map:
            mat_map = self._material_map(H, sub_count)
        else:
            mat_map = mat_list or [0] * sub_count
        subs = []
        for i in range(sub_count):
            b = sub_array + 0x40 * i
            if b + 0x40 > len(buf):
                break
            vif_start = read_ptr(buf, b + 0xC, b)
            vif_full = read_ptr(buf, b + 0x1C, b)
            sm = SubMesh()
            sm.index = i
            sm.material = mat_map[i] if i < len(mat_map) else 0
            if vif_start:
                sm.meshes = self._parse_vif_pair(buf, vif_start, vif_full)
            if sm.meshes:
                subs.append(sm)
        return subs

    def _parse_vif_pair(self, buf, vif_start, vif_full):
        unpacks = []
        for off in (vif_start, vif_full):
            if not off:
                continue
            try:
                _, ups = parse_packet(buf, off)
            except Exception:
                continue
            unpacks.extend(ups)

        meshes = []
        cur = None
        for u in unpacks:
            if u.fmt == 'V4-32':
                vals = u.floats()
                heads = set(wraw(v[3]) for v in vals)
                if heads <= {0, 0x8000}:
                    cur = {'pos': [(v[0], v[1], v[2]) for v in vals],
                           'w': [wraw(v[3]) for v in vals],
                           'uv': None, 'col': None, 'faces': []}
                    meshes.append(cur)
                else:
                    cur = None  # normals or other data
            elif u.fmt in ('V2-16', 'V2-32') and cur is not None:
                cur['uv'] = u.floats()
            elif u.fmt in ('V4-8', 'V3-8') and cur is not None:
                if cur['col'] is None:
                    cur['col'] = [tuple(c[:3]) for c in u.floats()]
        for m in meshes:
            m['faces'] = strip_faces(m['pos'], m['w'])
        return meshes

    # ---------------------------------------------------------- static models
    def _parse_static_groups(self):
        S = self.static
        kinds = ('backdrop', 'chevron', 'water', 'reflection')
        for ki, kind in enumerate(kinds):
            count = u16(S, 0x1C + 2 * ki)
            if not count:
                continue
            table = read_ptr(S, 0x24 + 4 * ki)
            if not table:
                continue
            for g in range(count):
                go = table + 8 * g
                model_count = u32(S, go) & 0xFFFF
                first = go + u32(S, go + 4)
                subs = []
                for m in range(model_count):
                    H = first + 0x40 + 0x50 * m
                    if H + 0x40 > len(S):
                        break
                    sub_count = u32(S, H)
                    if not (0 < sub_count <= 128):
                        continue
                    mat_rel = struct.unpack_from('<i', S, H + 8)[0]
                    mat_list = None
                    if mat_rel:
                        mo = go + mat_rel
                        if 0 < mo and mo + 2 * sub_count <= len(S):
                            mat_list = [u16(S, mo + 2 * i) for i in range(sub_count)]
                    try:
                        subs.extend(self._parse_model(S, H, mat_list))
                    except Exception as exc:
                        print('  ! static %s %d model %d failed: %s' % (kind, g, m, exc))
                self.static_groups.append((kind, g, subs))

    # ------------------------------------------------------- props / instances
    def _parse_prop_model(self, base):
        """Parse one 0x50-byte prop/instance model block in STATIC.DAT.

        The block holds a bounding box, then three VIF pointer pairs at
        +0x20/+0x24 (the rest are LOD variants) and three material indices at
        +0x38.  Pointers are relative to the slot itself.
        """
        S = self.static
        if base < 0 or base + 0x40 > len(S):
            return None
        sm = SubMesh()
        mats = [u16(S, base + 0x38 + 2 * k) for k in range(3)]
        sm.material = mats[0]
        slot = base + 0x20
        vif_start = read_ptr(S, slot, slot)
        vif_full = read_ptr(S, slot + 4, slot)
        if vif_start:
            sm.meshes = self._parse_vif_pair(S, vif_start, vif_full)
        return sm

    def _parse_props_instances(self):
        S = self.static
        M = self.streamed
        inst_count = u16(S, 0x34)
        prop_count = u16(S, 0x36)
        inst_offset = read_ptr(S, 0x38)
        prop_offset = read_ptr(S, 0x3C)

        for i in range(inst_count):
            sm = self._parse_prop_model(inst_offset + 0x50 * i)
            if sm is not None:
                sm.index = i
                self.instance_models.append(sm)
        # The old-style prop table only exists before static version 0x30.
        if self.version < 0x30:
            for i in range(prop_count):
                sm = self._parse_prop_model(prop_offset + 0x50 * i)
                if sm is not None:
                    sm.index = i
                    self.prop_models.append(sm)

        # Per-unit instance placements live at the end of the LOD block.
        # Each model index owns a run of 0x40-byte 4x4 matrices.
        for (unit, _so, lod_off, _ss, lod_size) in self.units:
            if not lod_size:
                continue
            d = lod_off + 0x10 + 0x88
            if d + 8 > len(M):
                continue
            idx_off = read_ptr(M, d, d)
            ptr_off = read_ptr(M, d + 4, d)
            if not idx_off or not ptr_off or idx_off + inst_count > len(M):
                continue
            for idx in range(inst_count):
                n = M[idx_off + idx]
                if not n:
                    continue
                mat_off = read_ptr(M, ptr_off + 4 * idx, d)
                if not mat_off:
                    continue
                for k in range(n):
                    off = mat_off + 0x40 * k
                    if off + 0x40 > len(M):
                        break
                    matrix = struct.unpack_from('<16f', M, off)
                    self.instances.append(
                        (idx, matrix, 'unit_%03d_inst_%02d_%02d'
                         % (unit.index, idx, k)))

        # Burnout 3 / Legends old-style props: per-unit counts in STATIC.DAT,
        # matrices in one contiguous array, placement order per unit.
        if self.version < 0x30 and prop_count:
            prop_mat_offset = read_ptr(S, 0x48)
            prop_ptr_offset = read_ptr(S, 0x4C)
            prop_num = 0
            for (unit, *_rest) in self.units:
                po = read_ptr(S, prop_ptr_offset + 4 * unit.index)
                if not po or po + prop_count > len(S):
                    continue
                for idx in range(prop_count):
                    n = S[po + idx]
                    for k in range(n):
                        off = prop_mat_offset + 0x40 * prop_num
                        prop_num += 1
                        if off + 0x40 > len(S):
                            continue
                        matrix = struct.unpack_from('<16f', S, off)
                        self.props.append(
                            (idx, matrix, 'unit_%03d_prop_%02d_%02d'
                             % (unit.index, idx, k)))

        # A few tracks carry stray prop/instance placements far outside the
        # modelled world (AS/C1_V1, for instance, has two cardboxes ~700 units
        # above its skyline).  The game never shows them, but exporting them
        # leaves floating boxes in the sky, so drop placements that sit well
        # outside the world's vertical extent.  The margin is generous enough
        # for rooftops, lamps and hanging signs.
        lo, hi = self._world_height()
        if hi > lo:
            low, high = lo - 50.0, hi + 50.0

            def on_world(placement):
                return low <= placement[1][13] <= high

            before = len(self.instances) + len(self.props)
            self.instances = [p for p in self.instances if on_world(p)]
            self.props = [p for p in self.props if on_world(p)]
            self.skipped_placements = before - len(self.instances) - len(self.props)

    def _world_height(self):
        """Lowest/highest vertex Y over the unit and static geometry."""
        lo, hi = 1e30, -1e30

        def scan(subs):
            nonlocal lo, hi
            for sm in subs:
                for mesh in sm.meshes:
                    for p in mesh['pos']:
                        if p[1] < lo:
                            lo = p[1]
                        if p[1] > hi:
                            hi = p[1]

        for (unit, *_rest) in self.units:
            scan(unit.submeshes)
        for (_kind, _group, subs) in self.static_groups:
            scan(subs)
        return lo, hi


def strip_faces(pos, wflags):
    """Burnout 3 strip: a triangle is emitted when its 3rd vertex W is 0."""
    n = len(pos)
    faces = []
    for i in range(n - 2):
        if wflags[i + 2] != 0:
            continue
        if i % 2:
            faces.append((i, i + 2, i + 1))
        else:
            faces.append((i, i + 1, i + 2))
    return faces
