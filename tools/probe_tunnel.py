"""Cast cross-section rays through ALL exported geometry around a unit's road.

Usage:  python tools/probe_tunnel.py 16 [16 17 ...]
"""
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from b3track import Track

tr = Track(os.environ.get('B3_TRACK', 'US/M1_V2'))
tex = {v['id']: v['name'] for v in tr.textures.values()}

def mname(i):
    if 0 <= i < len(tr.materials):
        m = tr.materials[i]
        return tex.get(m.texture['id'], '?') if m.texture else '-'
    return '?'

print('collecting triangles...')
TRIS = []
INFO = []
for (unit, *_r) in tr.units:
    for sm in unit.submeshes:
        for mm in sm.meshes:
            P = np.array(mm['pos'], dtype=np.float64)
            F = mm['faces']
            if not len(F):
                continue
            idx = np.array(F, dtype=np.int32)
            TRIS.append(P[idx])
            INFO.append(np.full(len(F), sm.material, dtype=np.int32))
TRIS = np.concatenate(TRIS)
MAT = np.concatenate(INFO)
print('triangles:', len(TRIS))

CEN = TRIS.mean(1)
RAD = 45.0

def nearest(p, d):
    sel = np.where(((CEN - p) ** 2).sum(1) < RAD * RAD)[0]
    if not len(sel):
        return None
    A = TRIS[sel, 0]; B = TRIS[sel, 1]; C = TRIS[sel, 2]
    e1 = B - A; e2 = C - A
    h = np.cross(d, e2)
    a = (e1 * h).sum(1)
    ok = np.abs(a) > 1e-9
    f = np.zeros_like(a); f[ok] = 1.0 / a[ok]
    s = p - A
    u = f * (s * h).sum(1)
    q = np.cross(s, e1)
    v = f * (d * q).sum(1)
    t = f * (e2 * q).sum(1)
    hit = ok & (u >= 0) & (u <= 1) & (v >= 0) & (u + v <= 1) & (t > 0.05)
    if not hit.any():
        return None
    tt = t[hit]
    k = np.argmin(tt)
    return float(tt[k]), int(MAT[sel][hit][k])

ROADMATS = (17, 18, 71, 72, 92, 5, 6)

def unit_road(uidx):
    pts = []
    for (unit, *_r) in tr.units:
        if unit.index != uidx:
            continue
        for sm in unit.submeshes:
            if mname(sm.material).lower().find('road') < 0:
                continue
            for mm in sm.meshes:
                pts += list(mm['pos'])
    return np.array(pts) if pts else None

def report(uidx):
    R = unit_road(uidx)
    if R is None or len(R) < 10:
        print('unit %d: no road' % uidx); return
    c = R.mean(0)
    X = np.column_stack([R[:, 0], R[:, 2]])
    w, v = np.linalg.eigh(np.cov(X.T))
    ax = v[:, np.argmax(w)]
    a = np.array([ax[0], 0.0, ax[1]]); a /= np.linalg.norm(a)
    e1 = np.cross(np.array([0., 1., 0.]), a); e1 /= np.linalg.norm(e1)
    up = np.array([0., 1., 0.])
    s = (R - c) @ a
    for frac in (0.25, 0.5, 0.75):
        target = s.min() + (s.max() - s.min()) * frac
        k = int(np.argmin(np.abs(s - target)))
        lo = max(0, k - 6)
        p = R[lo:k + 7].mean(0)
        print('--- unit %d  frac %.2f  road point %s  (y from %.1f to %.1f)' %
              (uidx, frac, p.round(1), R[:, 1].min(), R[:, 1].max()))
        rows = []
        holes = []
        for deg in range(0, 360, 15):
            th = math.radians(deg)
            d = math.cos(th) * e1 + math.sin(th) * up
            h = nearest(p, d)
            if h is None:
                holes.append(deg)
            rows.append((deg, h))
        labels = {0: 'right', 90: 'ceiling', 180: 'left', 270: 'floor'}
        for deg, h in rows:
            if deg % 30 == 0:
                lab = labels.get(deg, '')
                val = ('%.1f %s' % (h[0], mname(h[1]))) if h else 'HOLE'
                print('    %3d  %-8s %s' % (deg, lab, val))
        print('    holes:', holes)

for arg in sys.argv[1:]:
    report(int(arg))
