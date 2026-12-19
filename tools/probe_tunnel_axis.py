"""Find tunnel shells, then measure closure along each shell's centreline.

Rays are cast through every exported (sub-block) triangle.  For each station we
report how many of 24 in-plane directions hit geometry within 40 m, plus the
nearest hit straight up / left / right, so missing lining shows up as HOLEs.
"""
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from collections import defaultdict
from b3track import Track

tr = Track(os.environ.get('B3_TRACK', 'US/M1_V2'))
tex = {v['id']: v['name'] for v in tr.textures.values()}


def mname(i):
    if 0 <= i < len(tr.materials):
        m = tr.materials[i]
        return tex.get(m.texture['id'], '?') if m.texture else '-'
    return '?'


print('collecting triangles...')
TRIS, INFO = [], []
for (unit, *_r) in tr.units:
    for sm in unit.submeshes:
        for mm in sm.meshes:
            if not mm['faces']:
                continue
            P = np.asarray(mm['pos'], dtype=np.float64)
            idx = np.asarray(mm['faces'], dtype=np.int32)
            TRIS.append(P[idx])
            INFO.append(np.full(len(idx), sm.material, dtype=np.int32))
TRIS = np.concatenate(TRIS)
MAT = np.concatenate(INFO)
CEN = TRIS.mean(1)
print('triangles:', len(TRIS))

UP = np.array([0., 1., 0.])


def nearest(p, d, rad=40.0):
    sel = np.where(((CEN - p) ** 2).sum(1) < rad * rad)[0]
    if not len(sel):
        return None
    A = TRIS[sel, 0]; B = TRIS[sel, 1]; C = TRIS[sel, 2]
    e1 = B - A; e2 = C - A
    h = np.cross(d, e2)
    a = (e1 * h).sum(1)
    ok = np.abs(a) > 1e-9
    f = np.zeros_like(a)
    f[ok] = 1.0 / a[ok]
    s = p - A
    u = f * (s * h).sum(1)
    q = np.cross(s, e1)
    v = f * (d * q).sum(1)
    t = f * (e2 * q).sum(1)
    hit = ok & (u >= 0) & (u <= 1) & (v >= 0) & (u + v <= 1) & (t > 0.05)
    if not hit.any():
        return None
    tt = t[hit]
    k = int(np.argmin(tt))
    return float(tt[k]), int(MAT[sel][hit][k])


# ---- collect GL_tunnel vertices and cluster them into separate shells ------
shell = []
for (unit, *_r) in tr.units:
    for sm in unit.submeshes:
        n = mname(sm.material)
        if not n.startswith('GL_tunnel'):
            continue
        for mm in sm.meshes:
            shell.extend(mm['pos'])
S = np.array(shell)
print('tunnel vertices:', len(S))

CELL = 6.0
parent = list(range(len(S)))


def find(a):
    while parent[a] != a:
        parent[a] = parent[parent[a]]
        a = parent[a]
    return a


def union(a, b):
    ra, rb = find(a), find(b)
    if ra != rb:
        parent[rb] = ra


grid = defaultdict(list)
for i, p in enumerate(S):
    grid[(int(p[0] // CELL), int(p[1] // CELL), int(p[2] // CELL))].append(i)
for (cx, cy, cz), ids in grid.items():
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for j in grid.get((cx + dx, cy + dy, cz + dz), ()):
                    if j > ids[0]:
                        union(ids[0], j)
groups = defaultdict(list)
for i in range(len(S)):
    groups[find(i)].append(i)
clusters = sorted(groups.values(), key=len, reverse=True)
print('shell clusters:', [(len(c)) for c in clusters[:8]])

for ci, ids in enumerate(clusters):
    if len(ids) < 30:
        continue
    P = S[ids]
    c = P.mean(0)
    X = np.column_stack([P[:, 0], P[:, 2]])
    w, v = np.linalg.eigh(np.cov(X.T))
    ax = v[:, np.argmax(w)]
    a = np.array([ax[0], 0.0, ax[1]]); a /= np.linalg.norm(a)
    lat = np.cross(UP, a)
    s = (P - c) @ a
    print('\n===== cluster %d  (%d verts)  axis %s  centre %s' %
          (ci, len(ids), a.round(2), c.round(1)))
    print('  along %.0f..%.0f   lateral %.0f..%.0f   y %.0f..%.0f' % (
        s.min(), s.max(), ((P - c) @ lat).min(), ((P - c) @ lat).max(),
        P[:, 1].min(), P[:, 1].max()))

    bins = np.arange(s.min(), s.max() + 1e-6, 4.0)
    centres = []
    for k in range(len(bins) - 1):
        m = (s >= bins[k]) & (s < bins[k + 1])
        if m.sum() < 4:
            continue
        Q = P[m]
        floor = np.percentile(Q[:, 1], 8)
        edge = Q[np.abs(Q[:, 1] - floor) < 1.2]
        if len(edge) < 2:
            edge = Q
        mid = (edge[:, 0].mean(), floor, edge[:, 2].mean())
        centres.append((bins[k], mid))
    if not centres: 
        continue

    # widen across gaps: linearly interpolate centre for every 4 m station
    ss = np.array([q[0] for q in centres])
    xs = np.array([q[1][0] for q in centres])
    zs = np.array([q[1][2] for q in centres])
    ys = np.array([q[1][1] for q in centres])
    stations = np.arange(ss.min(), ss.max() + 1e-6, 4.0)
    cx = np.interp(stations, ss, xs)
    cz = np.interp(stations, ss, zs)
    cy = np.interp(stations, ss, ys)
    print('  %6s %-22s %5s %-16s %-16s %-16s %s' %
          ('s', 'centre', 'holes', 'up', 'left', 'right', 'coverage'))
    for i, sv in enumerate(stations):
        p = np.array([cx[i], cy[i] + 1.6, cz[i]])
        holes = 0
        res = {}
        for deg in range(0, 360, 15):
            th = math.radians(deg)
            d = math.cos(th) * lat + math.sin(th) * UP
            h = nearest(p, d)
            res[deg] = h
            if h is None:
                holes += 1
        def fmt(deg):
            h = res[deg]
            return 'HOLE' if h is None else '%.1f %s' % (h[0], mname(h[1]))
        if i % 2:
            continue
        print('  %6.0f (%.0f,%.0f,%.0f) %5d %-16s %-16s %-16s %d/24' % (
            sv, p[0], p[1], p[2], holes, fmt(90), fmt(180), fmt(0), 24 - holes))
