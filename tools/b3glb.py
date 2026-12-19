"""Minimal binary glTF (GLB) writer for the extracted track.

Builds one primitive per material (positions, normals, UVs, optional vertex
colours) and embeds the decoded PS2 textures as PNGs.  No third-party glTF
library is required.
"""
import copy
import io
import json
import struct

import numpy as np
from PIL import Image

from b3track import PlacedMesh


# --------------------------------------------------------------------- helpers
def _pad4(data):
    return data + b'\x00' * (-len(data) % 4)


def _alpha_stats(rgba, width, height):
    """Return (hole, solid, hi) alpha fractions.

    ``hole`` is the share of fully transparent texels, ``solid`` the share of
    fully opaque ones and ``hi`` the share of texels at least half opaque.
    """
    n = width * height
    if not n:
        return 0.0, 0.0, 0.0
    a = np.frombuffer(rgba, dtype=np.uint8).reshape(-1, 4)[:, 3]
    return (float((a < 8).mean()), float((a >= 250).mean()),
            float((a >= 128).mean()))


def _alpha_mode(rgba, width, height, mat_type=None, uses_alpha=False):
    """Pick a glTF alpha mode from the material flags and texture layout.

    The game only honours a texture's alpha channel for materials whose alpha
    dword carries the ``0x0D`` flag (see :attr:`b3track.Material.uses_alpha`).
    Every other PS2 texture may still contain alpha data -- most building,
    road and terrain textures do -- but drawing it as transparency punches
    holes in walls and roads that the game keeps solid.

    Among the materials that *do* use alpha, a texture with a mostly binary
    alpha channel (fences, foliage, signs, decals) becomes a hard cut-out,
    while one with a large share of mid-range alpha (glass, soft shadows,
    light glows) is alpha-blended.
    """
    if mat_type in (2, 3, 6) or not uses_alpha:
        return 'OPAQUE', None
    hole, solid, _hi = _alpha_stats(rgba, width, height)
    soft = max(0.0, 1.0 - hole - solid)
    if soft >= 0.10:
        return 'BLEND', None
    return 'MASK', 0.5


def alpha_for_material(mat):
    """Convenience wrapper: glTF alpha mode/cutoff for a track material."""
    if mat is None or mat.texture is None:
        return 'OPAQUE', None
    tex = mat.texture
    return _alpha_mode(tex['rgba'], tex['width'], tex['height'],
                       mat.type, mat.uses_alpha)


def transform_mesh(mesh, matrix):
    """Return a copy of a mesh block with a 4x4 row-major world matrix applied."""
    m = np.asarray(matrix, dtype=np.float64).reshape(4, 4)
    pos = np.asarray(mesh['pos'], dtype=np.float64)
    out = dict(mesh)
    if len(pos):
        out['pos'] = [tuple(row) for row in (pos @ m[:3, :3] + m[3, :3])]
    return out


#: Backdrop groups wider/longer than this (in track units) are the far horizon
#: panorama rings (17-23 km across on several tracks).  They are hollow shells
#: around the whole map and slice through nearby terrain when flown through, so
#: they are opt-in; the near backdrop chunks carry real scenery such as distant
#: city blocks, the far river bank and background bridges.
FAR_BACKDROP_EXTENT = 12000.0


#: Backdrop panorama shells (``GL_BD9_panb`` and friends) are a dozen
#: kilometre-wide quads that wrap the whole map.  In the game they are painted
#: as a distant skyline behind everything; as real geometry they slice through
#: the track.  Real backdrop scenery (mountains, bridges, banks) never has
#: triangles anywhere near this size, so any backdrop mesh block whose median
#: triangle area is larger than this is a sky shell and is dropped.
PANORAMA_TRI_AREA = 100000.0


def _mesh_median_area(mesh):
    """Median world-space area of a mesh block's triangles (0 for no faces)."""
    faces = mesh.get('faces')
    if not faces or len(faces) < 2:
        return 0.0
    pos = np.asarray(mesh['pos'], dtype=np.float64)
    f = np.asarray(faces)
    a, b, c = pos[f[:, 0]], pos[f[:, 1]], pos[f[:, 2]]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) * 0.5
    return float(np.median(area))


def _drop_panorama_shells(subs):
    """Return *subs* with backdrop sky-shell mesh blocks removed."""
    out = []
    dropped = 0
    for sm in subs:
        keep = [m for m in sm.meshes if _mesh_median_area(m) <= PANORAMA_TRI_AREA]
        dropped += len(sm.meshes) - len(keep)
        if not keep:
            continue
        if len(keep) != len(sm.meshes):
            sm = copy.copy(sm)
            sm.meshes = keep
        out.append(sm)
    if dropped:
        print('  dropped %d panorama shell mesh block(s)' % dropped)
    return out


#: Backdrop chunks contain coarse copies of the ground the playable track sits
#: on: a dark "city ground" plane underneath the streets and hill shells that
#: wrap the cuttings.  Drawn together they fight for the same pixels and the
#: backdrop copy paints its stretched, low-detail texture on top of the real
#: road.  Backdrop faces that land on an existing horizontal unit surface are
#: therefore removed.  The playable ground underneath covers the holes.
BACKDROP_GROUND_CELL = 4.0     # XZ height-map cell size, track units
BACKDROP_GROUND_DY = 4.0       # vertical tolerance around the unit surface
BACKDROP_GROUND_COVER = 0.25   # fraction of a face that must be covered

#: Some backdrop chunks contain a low-detail terrain shelf that floats 10-20
#: units above the real ground instead of lying exactly on it (``GL_BD1`` /
#: ``GL_BD6`` city plates).  Those are wide, flat faces over the playable
#: footprint; genuine backdrop structures (the AS skytrain deck, distant
#: hills) are either narrow or outside that footprint.  Such plates are
#: dropped as well.
BACKDROP_PLATE_AREA = 500.0    # track units^2
BACKDROP_PLATE_SLOPE = 0.5     # |normal.y| / |normal| above this = flat


def _unit_ground_grid(track):
    """Height map of the playable ground, used for backdrop overlap tests.

    Returns ``(keys, ymin, ymax)``: sorted int64 XZ cell ids and the lowest /
    highest horizontal unit surface in each cell, or ``None`` when the track
    has no units.  Only roughly horizontal triangles are stored -- they are the
    terrain, roads and pavements a backdrop ground plane can duplicate.
    """
    cell = BACKDROP_GROUND_CELL
    keys = []
    ys = []
    for (unit, *_rest) in track.units:
        for sm in unit.submeshes:
            for mesh in sm.meshes:
                faces = mesh.get('faces')
                if not faces:
                    continue
                pos = np.asarray(mesh['pos'], dtype=np.float64)
                f = np.asarray(faces)
                a, b, c = pos[f[:, 0]], pos[f[:, 1]], pos[f[:, 2]]
                n = np.cross(b - a, c - a)
                ln = np.linalg.norm(n, axis=1)
                horiz = np.abs(n[:, 1]) > 0.3 * np.maximum(ln, 1e-12)
                if not horiz.any():
                    continue
                pts = np.concatenate([a[horiz], b[horiz], c[horiz],
                                      (a[horiz] + b[horiz] + c[horiz]) / 3.0])
                gx = np.floor(pts[:, 0] / cell).astype(np.int64)
                gz = np.floor(pts[:, 2] / cell).astype(np.int64)
                keys.append(gx * 1000003 + gz)
                ys.append(pts[:, 1])
    if not keys:
        return None
    keys = np.concatenate(keys)
    ys = np.concatenate(ys)
    uniq, inv = np.unique(keys, return_inverse=True)
    ymin = np.full(uniq.size, np.inf)
    ymax = np.full(uniq.size, -np.inf)
    np.minimum.at(ymin, inv, ys)
    np.maximum.at(ymax, inv, ys)
    return uniq, ymin, ymax


def _backdrop_ground_mask(track, mesh):
    """Boolean mask of backdrop faces that interfere with the playable ground.

    Matches faces lying on a real horizontal track surface, plus wide flat
    terrain plates hovering above the playable footprint.
    """
    grid = getattr(track, '_backdrop_ground', None)
    if grid is None:
        grid = _unit_ground_grid(track)
        track._backdrop_ground = grid if grid is not None else False
    if not grid:
        return np.zeros(len(mesh['faces']), dtype=bool)
    keys, ymin, ymax = grid
    cell = BACKDROP_GROUND_CELL
    pos = np.asarray(mesh['pos'], dtype=np.float64)
    f = np.asarray(mesh['faces'])
    a, b, c = pos[f[:, 0]], pos[f[:, 1]], pos[f[:, 2]]
    n = np.cross(b - a, c - a)
    ln = np.linalg.norm(n, axis=1)
    horiz = np.abs(n[:, 1]) > 0.3 * np.maximum(ln, 1e-12)
    # Barycentric sample grid over every face.
    u, v = np.meshgrid(np.linspace(0.08, 0.92, 6), np.linspace(0.08, 0.92, 6))
    inside = (u + v) <= 1.0
    u = u[inside][None, :, None]
    v = v[inside][None, :, None]
    pts = a[:, None, :] + (b - a)[:, None, :] * u + (c - a)[:, None, :] * v
    gx = np.floor(pts[..., 0] / cell).astype(np.int64)
    gz = np.floor(pts[..., 2] / cell).astype(np.int64)
    q = gx * 1000003 + gz
    idx = np.clip(np.searchsorted(keys, q), 0, keys.size - 1)
    hit = keys[idx] == q
    low = np.where(hit, ymin[idx] - BACKDROP_GROUND_DY, np.inf)
    high = np.where(hit, ymax[idx] + BACKDROP_GROUND_DY, -np.inf)
    y = pts[..., 1]
    covered = (y >= low) & (y <= high)
    mask = horiz & (covered.mean(axis=1) >= BACKDROP_GROUND_COVER)
    # Wide flat terrain plates hovering a little above the real ground.
    flat = np.abs(n[:, 1]) > BACKDROP_PLATE_SLOPE * np.maximum(ln, 1e-12)
    area = ln * 0.5
    cen = (a + b + c) / 3.0
    cgx = np.floor(cen[:, 0] / cell).astype(np.int64)
    cgz = np.floor(cen[:, 2] / cell).astype(np.int64)
    cq = cgx * 1000003 + cgz
    cidx = np.clip(np.searchsorted(keys, cq), 0, keys.size - 1)
    over = keys[cidx] == cq
    mask |= flat & (area > BACKDROP_PLATE_AREA) & over
    return mask


def _drop_backdrop_overlap(track, subs):
    """Remove backdrop faces that cover or duplicate the playable ground."""
    out = []
    dropped = 0
    for sm in subs:
        kept = []
        changed = False
        for m in sm.meshes:
            faces = m.get('faces')
            if not faces:
                kept.append(m)
                continue
            mask = _backdrop_ground_mask(track, m)
            if not mask.any():
                kept.append(m)
                continue
            dropped += int(mask.sum())
            changed = True
            remaining = np.asarray(faces)[~mask]
            if not len(remaining):
                continue
            nm = dict(m)
            nm['faces'] = [tuple(int(i) for i in face) for face in remaining]
            kept.append(nm)
        if not kept:
            continue
        if changed:
            sm = copy.copy(sm)
            sm.meshes = kept
        out.append(sm)
    if dropped:
        print('  dropped %d backdrop face(s) interfering with the track ground'
              % dropped)
    return out


def _group_extent(subs):
    """Largest horizontal (XZ) size of a static group's geometry."""
    low_x = low_z = 1e30
    high_x = high_z = -1e30
    for sm in subs:
        for m in sm.meshes:
            for p in m['pos']:
                x, z = p[0], p[2]
                if x < low_x:
                    low_x = x
                if x > high_x:
                    high_x = x
                if z < low_z:
                    low_z = z
                if z > high_z:
                    high_z = z
    if high_x < low_x:
        return 0.0
    return max(high_x - low_x, high_z - low_z)


def export_static_groups(track, backdrop='none', reflection=False):
    """Yield ``(kind, group, submeshes)`` for the static groups to export.

    Backdrops are opt-in: the default ``'none'`` skips them entirely because
    they duplicate/cover the real track in a plain glTF viewer.  ``'near'``
    includes the near chunks, ``'all'`` every chunk; in both cases the far
    panorama shells and backdrop faces that interfere with the playable
    ground are removed.  *reflection* controls the water-reflection copies,
    which are low-detail duplicates of the backdrop and must never be drawn
    directly.
    """
    for (kind, group, subs) in track.static_groups:
        if kind == 'reflection':
            if reflection:
                yield kind, group, subs
        elif kind == 'backdrop':
            if backdrop == 'none':
                continue
            if backdrop != 'all' and _group_extent(subs) > FAR_BACKDROP_EXTENT:
                continue
            yield kind, group, _drop_backdrop_overlap(
                track, _drop_panorama_shells(subs))
        else:
            yield kind, group, subs


def instance_submeshes(track, unit_filter=None):
    """Flatten prop/instance placements into world-space sub-meshes."""
    out = []
    for models, placements in ((track.instance_models, track.instances),
                               (track.prop_models, track.props)):
        for (idx, matrix, name) in placements:
            if unit_filter is not None:
                try:
                    unit_id = int(name.split('_')[1])
                except (IndexError, ValueError):
                    unit_id = None
                if unit_id is not None and unit_id not in unit_filter:
                    continue
            if not (0 <= idx < len(models)):
                continue
            src = models[idx]
            if not src.meshes:
                continue
            pm = PlacedMesh()
            pm.index = idx
            pm.material = src.material
            pm.name = name
            pm.meshes = [transform_mesh(mesh, matrix)
                         for mesh in src.meshes if mesh['faces']]
            if pm.meshes:
                out.append(pm)
    return out


class _Builder:
    def __init__(self):
        self.bin = bytearray()
        self.views = []
        self.accessors = []

    def add_view(self, data, target=None):
        offset = len(self.bin)
        self.bin.extend(_pad4(data))
        view = {'buffer': 0, 'byteOffset': offset, 'byteLength': len(data)}
        if target:
            view['target'] = target
        self.views.append(view)
        return len(self.views) - 1

    def add_accessor(self, view, comp_type, count, type_, minv=None, maxv=None,
                     normalized=False):
        acc = {'bufferView': view, 'componentType': comp_type,
               'count': count, 'type': type_}
        if minv is not None:
            acc['min'] = minv
        if maxv is not None:
            acc['max'] = maxv
        if normalized:
            acc['normalized'] = True
        self.accessors.append(acc)
        return len(self.accessors) - 1


def _compute_normals(pos, faces):
    nrm = np.zeros_like(pos, dtype=np.float32)
    for (a, b, c) in faces:
        n = np.cross(pos[b] - pos[a], pos[c] - pos[a])
        ln = np.linalg.norm(n)
        if ln > 1e-12:
            n /= ln
            nrm[a] += n
            nrm[b] += n
            nrm[c] += n
    lens = np.linalg.norm(nrm, axis=1)
    lens[lens < 1e-12] = 1.0
    nrm /= lens[:, None]
    return nrm


# ------------------------------------------------------------------------ main
def write_glb(track, path, include_static=True, include_vertex_colors=False,
              unit_filter=None, progress=print, alpha=True, backdrop='none',
              reflection=False, include_instances=True):
    """Export the track to a .glb file."""
    # Collect mesh blocks grouped by material index.
    groups = {}
    line_materials = set()
    world_materials = set()

    def collect(subs, world=False):
        for sm in subs:
            mat = track.materials[sm.material] if 0 <= sm.material < len(track.materials) else None
            if mat is not None and mat.type == 2:
                # type 2 = reflection decals (no UVs, not world geometry)
                continue
            key = sm.material if 0 <= sm.material < len(track.materials) else 0
            if mat is not None and mat.type == 3:
                # type 3 = line geometry (bridge cables, railings): the VIF
                # stream holds vertex pairs, not strips
                line_materials.add(key)
            if world:
                world_materials.add(key)
            bucket = groups.setdefault(key, [])
            is_line = mat is not None and mat.type == 3
            for m in sm.meshes:
                if not m['faces'] and not is_line:
                    continue
                bucket.append(m)

    for (unit, *_rest) in track.units:
        if unit_filter is not None and unit.index not in unit_filter:
            continue
        collect(unit.submeshes, world=True)
    if include_static:
        for (kind, _g, subs) in export_static_groups(track, backdrop, reflection):
            # Backdrop models are authored single-sided: the game only ever sees
            # them from the road.  Treating them as world geometry (two-sided)
            # exposes their back faces as huge silhouettes cutting across the
            # sky, so only world geometry is marked two-sided below.
            collect(subs, world=kind != 'backdrop')
    if include_instances:
        collect(instance_submeshes(track, unit_filter), world=True)

    if not groups:
        raise ValueError('no geometry to export')

    builder = _Builder()
    materials = []
    gltf_materials = []
    mat_index_map = {}
    image_cache = {}     # tex offset -> image index
    images = []
    textures = []

    # ---- materials + images ------------------------------------------------
    for mi in sorted(groups):
        mat = track.materials[mi] if 0 <= mi < len(track.materials) else None
        gmat = {'name': mat.name if mat else 'material_%03d' % mi,
                'pbrMetallicRoughness': {'metallicFactor': 0.0,
                                         'roughnessFactor': 0.85},
                # The game's terrain, hillsides and tunnel linings are modelled
                # as open single-sided shells.  Viewers that honour the source
                # cull flag therefore see straight through tunnel walls and
                # hillsides once the camera is inside them, so render world
                # surfaces two-sided.  Backdrop-only materials stay single-sided
                # because their back faces are giant untextured silhouettes.
                'doubleSided': mi in world_materials}
        if mat and mat.texture:
            tex = mat.texture
            if alpha:
                mode, cutoff = alpha_for_material(mat)
            else:
                mode, cutoff = 'OPAQUE', None
            gmat['alphaMode'] = mode
            if cutoff:
                gmat['alphaCutoff'] = cutoff
            if mode == 'OPAQUE':
                gmat['pbrMetallicRoughness']['baseColorFactor'] = [1, 1, 1, 1]
            off = tex['tex_offset']
            img_idx = image_cache.get(off)
            if img_idx is None:
                im = Image.frombytes('RGBA', (tex['width'], tex['height']), tex['rgba'])
                # premultiply nothing; just store the PNG
                buf = io.BytesIO()
                im.save(buf, format='PNG', optimize=False)
                png = buf.getvalue()
                view = builder.add_view(png)
                img_idx = len(images)
                images.append({'bufferView': view, 'mimeType': 'image/png'})
                image_cache[off] = img_idx
            if not any(t['source'] == img_idx for t in textures):
                textures.append({'sampler': 0, 'source': img_idx})
            tex_idx = next(i for i, t in enumerate(textures) if t['source'] == img_idx)
            gmat['pbrMetallicRoughness']['baseColorTexture'] = {'index': tex_idx}
            if alpha and mode == 'BLEND' and 'shadow' in tex['name'].lower():
                # Shadow textures are alpha masks: their RGB is often white
                # (e.g. WF_Palm_shadow), which would paint bright silhouettes.
                # Force black so blending darkens the ground.
                gmat['pbrMetallicRoughness']['baseColorFactor'] = [0, 0, 0, 1]
        mat_index_map[mi] = len(gltf_materials)
        gltf_materials.append(gmat)

    # ---- geometry -----------------------------------------------------------
    primitives = []
    for mi in sorted(groups):
        blocks = groups[mi]
        mat = track.materials[mi] if 0 <= mi < len(track.materials) else None
        is_line = mi in line_materials
        # Line primitives (bridge cables, railings) and untextured materials
        # (backdrop plates) carry their entire colour in the vertex colours, so
        # they must always be exported; textured world geometry only needs them
        # when explicitly requested.
        want_col = (include_vertex_colors or is_line
                    or (mat is not None and mat.texture is None))
        all_pos = []
        all_uv = []
        all_col = []
        all_idx = []
        base = 0
        for m in blocks:
            pos = np.asarray(m['pos'], dtype=np.float32)
            n = len(pos)
            all_pos.append(pos)
            if m.get('uv') and len(m['uv']) >= n:
                all_uv.append(np.asarray(m['uv'], dtype=np.float32))
            else:
                all_uv.append(np.zeros((n, 2), dtype=np.float32))
            if want_col and m.get('col') and len(m['col']) >= n:
                c = np.asarray(m['col'], dtype=np.float32) / 255.0
                c = np.clip(c * 2.0, 0.0, 1.0)   # PS2 vertex colours are half-range
                # The doubled value is an sRGB byte (what the PS2 framebuffer
                # shows); glTF COLOR_0 is linear, so convert it or cables and
                # untextured plates come out washed-out near white.
                c = np.where(c <= 0.04045, c / 12.92,
                             ((c + 0.055) / 1.055) ** 2.4)
                all_col.append(c.astype(np.float32))
            else:
                all_col.append(np.ones((n, 3), dtype=np.float32))
            if mi in line_materials:
                # consecutive vertices form one send primitive (a, a+1); GL_LINES
                all_idx.append(np.arange(base, base + (n & ~1), dtype=np.uint32))
            else:
                idx = np.asarray(m['faces'], dtype=np.uint32).reshape(-1, 3)
                all_idx.append(idx + base)
            base += n

        pos = np.concatenate(all_pos, axis=0)
        uv = np.concatenate(all_uv, axis=0)
        col = np.concatenate(all_col, axis=0)
        if all_idx:
            idx = np.concatenate(all_idx, axis=0)
        else:
            idx = np.zeros(0, dtype=np.uint32)
        nrm = None if is_line else _compute_normals(pos, idx)

        pos_view = builder.add_view(pos.tobytes(), 34962)
        uv_view = builder.add_view(uv.tobytes(), 34962)
        idx_view = builder.add_view(idx.astype(np.uint32).tobytes(), 34963)

        attrs = {
            'POSITION': builder.add_accessor(
                pos_view, 5126, len(pos), 'VEC3',
                minv=[float(x) for x in pos.min(axis=0)],
                maxv=[float(x) for x in pos.max(axis=0)]),
            'TEXCOORD_0': builder.add_accessor(uv_view, 5126, len(uv), 'VEC2'),
        }
        if nrm is not None:
            nrm_view = builder.add_view(nrm.tobytes(), 34962)
            attrs['NORMAL'] = builder.add_accessor(nrm_view, 5126, len(nrm), 'VEC3')
        if want_col:
            col_view = builder.add_view(col.tobytes(), 34962)
            attrs['COLOR_0'] = builder.add_accessor(col_view, 5126, len(col), 'VEC3')

        prim = {
            'attributes': attrs,
            'indices': builder.add_accessor(idx_view, 5125, idx.size, 'SCALAR'),
            'material': mat_index_map[mi],
            'mode': 1 if is_line else 4,
        }
        primitives.append(prim)
        if is_line:
            progress('  material %-16s %7d verts %7d line segments'
                     % (gltf_materials[mat_index_map[mi]]['name'], len(pos), len(idx) // 2))
        else:
            progress('  material %-16s %7d verts %7d tris'
                     % (gltf_materials[mat_index_map[mi]]['name'], len(pos), len(idx) // 3))

    # ---- assemble -----------------------------------------------------------
    gltf = {
        'asset': {'version': '2.0',
                  'generator': 'burnout3-track-extractor'},
        'scene': 0,
        'scenes': [{'nodes': [0]}],
        'nodes': [{'mesh': 0, 'name': 'track'}],
        'meshes': [{'name': 'track', 'primitives': primitives}],
        'materials': gltf_materials,
        'samplers': [{'magFilter': 9729, 'minFilter': 9987,
                      'wrapS': 10497, 'wrapT': 10497}],
        'images': images,
        'textures': textures,
        'bufferViews': builder.views,
        'accessors': builder.accessors,
        'buffers': [{'byteLength': len(_pad4(bytes(builder.bin)))}],
    }

    json_bytes = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    json_bytes += b' ' * (-len(json_bytes) % 4)
    bin_bytes = bytes(builder.bin) + b'\x00' * (-len(builder.bin) % 4)
    total = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)

    with open(path, 'wb') as f:
        f.write(b'glTF')
        f.write(struct.pack('<II', 2, total))
        f.write(struct.pack('<II', len(json_bytes), 0x4E4F534A))  # JSON
        f.write(json_bytes)
        f.write(struct.pack('<II', len(bin_bytes), 0x004E4942))  # BIN
        f.write(bin_bytes)
    progress('wrote %s (%.1f MB, %d primitives, %d textures)'
             % (path, total / 1048576.0, len(primitives), len(images)))
    return total
