"""Software rasterizer preview for the extracted Burnout 3 track.

Renders a perspective view with textures + baked vertex colours so the decoded
geometry and material mapping can be checked by eye.

    python tools/render_preview.py US/M1_V2 --out out/preview.png
"""
import argparse
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from b3track import Track


def look_at(eye, target, up=(0.0, 1.0, 0.0)):
    eye = np.asarray(eye, dtype=np.float64)
    target = np.asarray(target, dtype=np.float64)
    f = target - eye
    f /= np.linalg.norm(f)
    up = np.asarray(up, dtype=np.float64)
    s = np.cross(f, up)
    s /= np.linalg.norm(s)
    u = np.cross(s, f)
    m = np.eye(4)
    m[0, :3] = s
    m[1, :3] = u
    m[2, :3] = -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m


def perspective(fovy_deg, aspect, near, far):
    f = 1.0 / np.tan(np.radians(fovy_deg) / 2.0)
    m = np.zeros((4, 4))
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = 2 * far * near / (near - far)
    m[3, 2] = -1.0
    return m


def load_textures(track):
    out = {}
    for tex in track.texture_order:
        a = np.frombuffer(tex['rgba'], dtype=np.uint8)
        a = a.reshape(tex['height'], tex['width'], 4).astype(np.float32) / 255.0
        out[tex['tex_offset']] = a
    return out


def render(track, width, height, eye, target, fovy=55.0, flip_v=True,
           shade=True, max_tris=None, use_vcol=True):
    texs = load_textures(track)
    view = look_at(eye, target)
    proj = perspective(fovy, width / height, 5.0, 20000.0)
    vp = proj @ view

    color = np.zeros((height, width, 3), dtype=np.float32)
    color[:] = (0.52, 0.68, 0.88)          # sky
    zbuf = np.full((height, width), np.inf, dtype=np.float32)

    # gather triangles
    tris = []
    for (unit, *_rest) in track.units:
        for sm in unit.submeshes:
            mat = track.materials[sm.material] if 0 <= sm.material < len(track.materials) else None
            tex = texs.get(mat.texture['tex_offset']) if mat and mat.texture else None
            for m in sm.meshes:
                if not m['faces']:
                    continue
                pos = np.asarray(m['pos'], dtype=np.float64)
                uv = m['uv']
                uv = np.asarray(uv, dtype=np.float64) if uv else None
                col = m['col']
                col = np.asarray(col, dtype=np.float32) / 255.0 if col else None
                tris.append((pos, uv, col, tex, m['faces']))
    if max_tris:
        tris = tris[:max_tris]
    # static groups (backdrop etc.)
    for (kind, g, subs) in track.static_groups:
        for sm in subs:
            mat = track.materials[sm.material] if 0 <= sm.material < len(track.materials) else None
            tex = texs.get(mat.texture['tex_offset']) if mat and mat.texture else None
            for m in sm.meshes:
                if not m['faces']:
                    continue
                pos = np.asarray(m['pos'], dtype=np.float64)
                uv = np.asarray(m['uv'], dtype=np.float64) if m['uv'] else None
                col = np.asarray(m['col'], dtype=np.float32) / 255.0 if m['col'] else None
                tris.append((pos, uv, col, tex, m['faces']))

    ntri = sum(len(t[4]) for t in tris)
    print('rasterizing %d triangles (static groups included)...' % ntri)

    light = np.array([0.35, 0.85, -0.35])
    light /= np.linalg.norm(light)

    done = 0
    for pos, uv, col, tex, faces in tris:
        # project vertices
        hom = np.concatenate([pos, np.ones((len(pos), 1))], axis=1)
        clip = hom @ vp.T
        w = clip[:, 3]
        ok = w > 1e-3
        ndc = np.full((len(pos), 3), np.nan)
        ndc[ok] = clip[ok, :3] / w[ok, None]
        sx = (ndc[:, 0] * 0.5 + 0.5) * width
        sy = (1.0 - (ndc[:, 1] * 0.5 + 0.5)) * height
        sz = ndc[:, 2]

        shade_tri = None
        if shade:
            a = pos[faces[0][0]]
        for (ia, ib, ic) in faces:
            if not (ok[ia] and ok[ib] and ok[ic]):
                continue
            x0, y0 = sx[ia], sy[ia]
            x1, y1 = sx[ib], sy[ib]
            x2, y2 = sx[ic], sy[ic]
            minx = int(max(0, np.floor(min(x0, x1, x2))))
            maxx = int(min(width - 1, np.ceil(max(x0, x1, x2))))
            miny = int(max(0, np.floor(min(y0, y1, y2))))
            maxy = int(min(height - 1, np.ceil(max(y0, y1, y2))))
            if minx > maxx or miny > maxy:
                continue
            area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
            if abs(area) < 1e-9:
                continue
            px = np.arange(minx, maxx + 1) + 0.5
            py = np.arange(miny, maxy + 1) + 0.5
            gx, gy = np.meshgrid(px, py)
            w0 = ((x1 - gx) * (y2 - gy) - (x2 - gx) * (y1 - gy)) / area
            w1 = ((x2 - gx) * (y0 - gy) - (x0 - gx) * (y2 - gy)) / area
            w2 = 1.0 - w0 - w1
            mask = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if not mask.any():
                continue
            iz = (w0 / w[ia] + w1 / w[ib] + w2 / w[ic])
            with np.errstate(divide='ignore', invalid='ignore'):
                depth = 1.0 / iz
            sub_z = zbuf[miny:maxy + 1, minx:maxx + 1]
            m2 = mask & (depth < sub_z)
            if not m2.any():
                continue

            # interpolate perspective-correct attributes
            iw0 = w0 / w[ia]
            iw1 = w1 / w[ib]
            iw2 = w2 / w[ic]
            iwsum = iw0 + iw1 + iw2
            b0, b1, b2 = iw0 / iwsum, iw1 / iwsum, iw2 / iwsum

            if tex is not None and uv is not None and len(uv) >= len(pos):
                tu = uv[ia, 0] * b0 + uv[ib, 0] * b1 + uv[ic, 0] * b2
                tv = uv[ia, 1] * b0 + uv[ib, 1] * b1 + uv[ic, 1] * b2
                if flip_v:
                    tv = 1.0 - tv
                th, tw = tex.shape[:2]
                ti = np.clip((tu * tw).astype(np.int32) % tw, 0, tw - 1)
                tj = np.clip((tv * th).astype(np.int32) % th, 0, th - 1)
                samp = tex[tj, ti, :3]
                if use_vcol and col is not None and len(col) >= len(pos):
                    cc = (col[ia] * b0[..., None] + col[ib] * b1[..., None]
                          + col[ic] * b2[..., None])
                    samp = samp * (0.25 + 0.95 * cc)
            elif col is not None and len(col) >= len(pos):
                samp = (col[ia] * b0[..., None] + col[ib] * b1[..., None]
                        + col[ic] * b2[..., None])
            else:
                samp = np.full((*b0.shape, 3), 0.6, dtype=np.float32)

            if shade:
                n = np.cross(pos[ib] - pos[ia], pos[ic] - pos[ia])
                ln = np.linalg.norm(n)
                if ln > 0:
                    n = n / ln
                    lam = abs(float(n @ light))
                    samp = samp * (0.55 + 0.6 * lam)

            dst = color[miny:maxy + 1, minx:maxx + 1]
            dst[m2] = np.clip(samp[m2], 0.0, 1.0)
            sub_z[m2] = depth[m2]
            done += 1

    print('rasterized %d triangle fragments-groups' % done)
    img = (np.clip(color, 0, 1) * 255.0).astype(np.uint8)
    return Image.fromarray(img)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('track')
    ap.add_argument('--out', default='out/preview.png')
    ap.add_argument('--width', type=int, default=1280)
    ap.add_argument('--height', type=int, default=720)
    ap.add_argument('--view', default='overview')
    ap.add_argument('--no-flip-v', action='store_true')
    ap.add_argument('--no-shade', action='store_true')
    ap.add_argument('--no-vcol', action='store_true')
    args = ap.parse_args()

    track = Track(args.track)

    xs, ys, zs = [], [], []
    for (unit, *_r) in track.units:
        for sm in unit.submeshes:
            for m in sm.meshes:
                if m['pos']:
                    p = np.asarray(m['pos'])
                    xs.append(p[:, 0]); ys.append(p[:, 1]); zs.append(p[:, 2])
    xs = np.concatenate(xs); ys = np.concatenate(ys); zs = np.concatenate(zs)
    cx, cz = (xs.min() + xs.max()) / 2, (zs.min() + zs.max()) / 2
    print('bbox x %.0f..%.0f y %.0f..%.0f z %.0f..%.0f'
          % (xs.min(), xs.max(), ys.min(), ys.max(), zs.min(), zs.max()))

    views = {
        'overview': ((cx, ys.max() + 500, zs.max() + 1200),
                     (cx, ys.mean(), cz)),
        'aerial': ((cx, ys.max() + 2600, cz + 1), (cx, ys.mean(), cz)),
        'low': ((xs.min() + 1200, ys.mean() + 60, zs.max() + 200),
                (cx, ys.mean() + 40, cz)),
        'start': ((xs.min() + 60, ys.mean() + 40, zs.min() + 140),
                  (xs.min() + 900, ys.mean() + 30, zs.min() + 320)),
    }
    eye, target = views[args.view]
    img = render(track, args.width, args.height, eye, target,
                 flip_v=not args.no_flip_v, shade=not args.no_shade,
                 use_vcol=not args.no_vcol)
    os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
    img.save(args.out)
    print('saved', args.out)


if __name__ == '__main__':
    main()
