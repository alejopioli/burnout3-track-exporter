"""Export Burnout 3 PS2 track geometry to OBJ + MTL (+ optional GLB).

Tracks live in ``TRACKS/<REGION>/<TRACK>`` (e.g. ``TRACKS/US/M1_V2``); pass
``REGION/TRACK`` on the command line.  A bare name works too when only one
region has that track, and a plain folder path is accepted as well.

Usage:
    python tools/export_track.py US/M1_V2
    python tools/export_track.py US/M1_V2 --glb --standalone
    python tools/export_track.py EU/C1_V1 --out out/chicago --units 0-19
"""
import argparse
import os
import re
import sys
import time

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from b3track import Track, available_tracks, resolve_track


def safe_name(name):
    return re.sub(r'[^A-Za-z0-9._-]+', '_', name).strip('_') or 'tex'


def parse_range(text, count):
    if text in (None, '', 'all'):
        return list(range(count))
    out = []
    for part in text.split(','):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            a, b = part.split('-', 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return [i for i in out if 0 <= i < count]


def write_standalone(glb_path, out_dir, name, title=None):
    """Write <name>_preview.html with the GLB base64-embedded.

    A page opened from the filesystem cannot fetch neighbouring files, so
    embedding the model makes a viewer that works with a plain double-click.
    *title* is the label shown in the page heading (defaults to *name*).
    """
    import base64

    template_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 'preview_template.html')
    with open(template_path, 'r', encoding='utf-8') as f:
        html = f.read()
    with open(glb_path, 'rb') as f:
        data = f.read()
    payload = base64.b64encode(data).decode('ascii')
    html = (html.replace('__TRACK_NAME__', title or name)
                .replace('__GLB_BASE64__', payload))

    path = os.path.join(out_dir, name + '_preview.html')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)
    print('wrote %s (%.1f MB, self-contained — double-click to view)'
          % (path, os.path.getsize(path) / 1048576.0))


def main():
    ap = argparse.ArgumentParser(
        description='Export a ripped Burnout 3 PS2 track folder to OBJ/GLB.',
        epilog='tracks: ' + '; '.join('%s: %s' % (r, ', '.join(t))
                                      for r, t in available_tracks().items()))
    ap.add_argument('track',
                    help="track to export: REGION/TRACK (e.g. US/M1_V2), a bare "
                         "name that is unique across regions, or a folder path")
    ap.add_argument('--out', default=None,
                    help='output directory (default: out/<REGION>_<TRACK>)')
    ap.add_argument('--units', default='all', help='unit range, e.g. 0-19 or all')
    ap.add_argument('--no-static', action='store_true',
                    help='skip static groups (backdrop/chevron/water)')
    ap.add_argument('--no-textures', action='store_true')
    ap.add_argument('--min-triangles', type=int, default=0)
    ap.add_argument('--glb', action='store_true', help='also write a .glb')
    ap.add_argument('--vcol', action='store_true',
                    help='write doubled PS2 vertex colours into the OBJ')
    ap.add_argument('--obj-only', action='store_true', help='skip OBJ, write GLB only')
    ap.add_argument('--standalone', action='store_true',
                    help='write <track>_preview.html with the GLB embedded, '
                         'so it opens by double-click (implies --glb)')
    ap.add_argument('--no-alpha', action='store_true',
                    help='force every material opaque (debugging aid)')
    ap.add_argument('--backdrop', action='store_true',
                    help='include the near backdrop chunks (distant city '
                         'blocks, far river bank, background bridges); '
                         'excluded by default. WARNING: backdrop mode may '
                         'include geometry that clips through the track, so '
                         'it is not recommended if you just want to see the '
                         'track')
    ap.add_argument('--all-backdrop', action='store_true',
                    help='include every backdrop chunk, even the far horizon '
                         'panorama rings (hollow shells 17-23 km across that '
                         'cut through nearby terrain); implies --backdrop. '
                         'Same clipping caveat: may include geometry that '
                         'clips through the track')
    ap.add_argument('--reflection', action='store_true',
                    help='include the water-reflection static group (low-detail '
                         'duplicates of the backdrop/buildings, only meant to be '
                         'seen mirrored in water)')
    ap.add_argument('--no-instances', action='store_true',
                    help='skip prop/instance models (trees, palms, lamps, '
                         'parked cars, benches, roadworks)')
    args = ap.parse_args()
    if args.standalone:
        args.glb = True
    if args.all_backdrop:
        args.backdrop = True
    backdrop_mode = 'all' if args.all_backdrop else 'near' if args.backdrop else 'none'

    try:
        ref = resolve_track(args.track)
    except LookupError as exc:
        ap.error(str(exc))

    out_dir = args.out or os.path.join('out', ref.base)
    tex_dir = os.path.join(out_dir, 'textures')
    os.makedirs(tex_dir, exist_ok=True)

    t0 = time.time()
    track = Track(ref.path)
    print('track %s  (%s)' % (ref.label, ref.path))
    print('version 0x%02X | %d textures | %d materials | %d units | %d static groups'
          % (track.version, len(track.textures), len(track.materials),
             len(track.units), len(track.static_groups)))
    print('props/instances: %d instance models / %d placements, '
          '%d prop models / %d placements'
          % (len(track.instance_models), len(track.instances),
             len(track.prop_models), len(track.props)))
    if track.skipped_placements:
        print('skipped %d off-world prop/instance placements'
              % track.skipped_placements)

    # ---- textures -----------------------------------------------------------
    # Only textures that a material actually draws with a cut-out or blend
    # need an alpha map; PS2 textures carry alpha data the game ignores.
    from b3glb import alpha_for_material, export_static_groups, instance_submeshes
    tex_alpha_mode = {}
    for m in track.materials:
        tex = m.texture
        if not tex:
            continue
        mode, _cutoff = alpha_for_material(m)
        if mode != 'OPAQUE':
            tex_alpha_mode[tex['tex_offset']] = mode

    tex_path = {}
    alpha_path = {}
    alpha_info = {}
    if not args.no_textures:
        for tex in track.texture_order:
            fn = 'tex%03d_%s.png' % (tex['id'], safe_name(tex['name']))
            path = os.path.join(tex_dir, fn)
            if not os.path.exists(path):
                im = Image.frombytes('RGBA', (tex['width'], tex['height']), tex['rgba'])
                im.save(path)
            tex_path[tex['tex_offset']] = 'textures/' + fn
            mode = tex_alpha_mode.get(tex['tex_offset'])
            if mode and not args.no_alpha:
                afn = 'tex%03d_%s_alpha.png' % (tex['id'], safe_name(tex['name']))
                apath = os.path.join(tex_dir, afn)
                if not os.path.exists(apath):
                    alpha = np.frombuffer(tex['rgba'], dtype=np.uint8).reshape(-1, 4)[:, 3]
                    Image.frombytes('L', (tex['width'], tex['height']),
                                    alpha.tobytes()).save(apath)
                alpha_path[tex['tex_offset']] = 'textures/' + afn
                alpha_info[tex['tex_offset']] = mode
        print('wrote %d textures (+%d alpha maps) in %.1fs'
              % (len(tex_path), len(alpha_path), time.time() - t0))

    unit_ids = parse_range(args.units, len(track.units))
    unit_set = set(unit_ids)
    selected = [unit for (unit, *_r) in track.units if unit.index in unit_set]

    # ---- GLB ----------------------------------------------------------------
    if args.glb:
        from b3glb import write_glb
        glb_path = os.path.join(out_dir, ref.base + '.glb')
        print('building GLB...')
        write_glb(track, glb_path, include_static=not args.no_static,
                  include_vertex_colors=args.vcol, unit_filter=unit_set,
                  alpha=not args.no_alpha, backdrop=backdrop_mode,
                  reflection=args.reflection,
                  include_instances=not args.no_instances)
        if args.standalone:
            write_standalone(glb_path, out_dir, ref.base, title=ref.label)
    if args.obj_only:
        print('total %.1fs' % (time.time() - t0))
        return

    # ---- write OBJ ----------------------------------------------------------
    base = ref.base
    obj_path = os.path.join(out_dir, base + '.obj')
    mtl_path = obj_path[:-4] + '.mtl'
    verts = 0
    faces = 0
    used_mats = set()

    def write_group(f, sm, name, vbase):
        nonlocal verts, faces
        if not sm.meshes:
            return vbase
        mat = track.materials[sm.material] if 0 <= sm.material < len(track.materials) else None
        if mat is not None and mat.type == 2:
            # type 2 = reflection decals (no UVs, not world geometry)
            return vbase
        is_line = mat is not None and mat.type == 3
        matname = mat.name if mat else 'material_000'
        for mi, m in enumerate(sm.meshes):
            if is_line:
                if len(m['pos']) < 2:
                    continue
            elif not m['faces'] or len(m['faces']) < args.min_triangles:
                continue
            pos = m['pos']
            uv = m['uv']
            col = m['col']
            has_uv = bool(uv) and len(uv) >= len(pos)
            has_col = args.vcol and bool(col) and len(col) >= len(pos)
            f.write('g %s_sub%03d_%d\n' % (name, sm.index, mi))
            f.write('usemtl %s\n' % matname)
            used_mats.add(matname)
            if has_col:
                for p, c in zip(pos, col):
                    f.write('v %.4f %.4f %.4f %.4f %.4f %.4f\n'
                            % (p[0], p[1], p[2],
                               min(1.0, c[0] * 2 / 255.0),
                               min(1.0, c[1] * 2 / 255.0),
                               min(1.0, c[2] * 2 / 255.0)))
            else:
                for p in pos:
                    f.write('v %.4f %.4f %.4f\n' % p)
            if has_uv:
                for t in uv[:len(pos)]:
                    f.write('vt %.6f %.6f\n' % (t[0], 1.0 - t[1]))
            else:
                for _ in pos:
                    f.write('vt 0 0\n')
            if is_line:
                # PS2 line primitives hold consecutive vertex pairs
                for k in range(0, len(pos) - 1, 2):
                    f.write('l %d %d\n' % (vbase + k + 1, vbase + k + 2))
            else:
                for (a, b, c) in m['faces']:
                    if has_uv:
                        f.write('f %d/%d %d/%d %d/%d\n'
                                % (vbase + a + 1, vbase + a + 1,
                                   vbase + b + 1, vbase + b + 1,
                                   vbase + c + 1, vbase + c + 1))
                    else:
                        f.write('f %d %d %d\n' % (vbase + a + 1, vbase + b + 1, vbase + c + 1))
            vbase += len(pos)
            verts += len(pos)
            faces += len(pos) // 2 if is_line else len(m['faces'])
        return vbase

    with open(obj_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# Burnout 3 Takedown track: %s\n' % ref.label)
        f.write('mtllib %s\n' % os.path.basename(mtl_path))
        vbase = 0
        for unit in selected:
            for sm in unit.submeshes:
                vbase = write_group(f, sm, unit.name, vbase)
        if not args.no_static:
            for (kind, g, subs) in export_static_groups(track, backdrop_mode,
                                                        args.reflection):
                for sm in subs:
                    vbase = write_group(f, sm, '%s_%03d' % (kind, g), vbase)
        if not args.no_instances:
            for sm in instance_submeshes(track, unit_set):
                vbase = write_group(f, sm, sm.name, vbase)

    # ---- write MTL ----------------------------------------------------------
    with open(mtl_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# Burnout 3 materials\n')
        for mat in track.materials:
            if mat.name not in used_mats:
                continue
            f.write('\nnewmtl %s\n' % mat.name)
            f.write('Ka 1.000 1.000 1.000\n')
            shadow = bool(mat.texture and 'shadow' in mat.texture['name'].lower()
                          and not args.no_alpha and mat.uses_alpha
                          and alpha_info.get(mat.texture['tex_offset']) == 'BLEND')
            # Shadow textures are alpha masks; a white Kd paints bright silhouettes.
            f.write('Kd %s\n' % ('0.000 0.000 0.000' if shadow else '1.000 1.000 1.000'))
            f.write('Ks 0.000 0.000 0.000\n')
            f.write('d 1.0\nillum 1\n')
            if mat.two_sided:
                f.write('# two-sided\n')
            if mat.texture is not None:
                tp = tex_path.get(mat.texture['tex_offset'])
                if tp:
                    f.write('map_Kd %s\n' % tp)
                    ap = alpha_path.get(mat.texture['tex_offset']) if mat.uses_alpha else None
                    if ap:
                        # separate grayscale alpha map: colour textures are not
                        # valid OBJ transparency maps (importers read a channel)
                        f.write('map_d %s\n' % ap)
                        mode = alpha_info.get(mat.texture['tex_offset'])
                        if mode == 'BLEND':
                            f.write('# soft-edged decal (alpha blend)\n')
                        else:
                            f.write('# cut-out alpha\n')

    print('wrote %s\n  %d units, %d vertices, %d triangles, %d materials used'
          % (obj_path, len(selected), verts, faces, len(used_mats)))
    print('total %.1fs' % (time.time() - t0))


if __name__ == '__main__':
    main()
