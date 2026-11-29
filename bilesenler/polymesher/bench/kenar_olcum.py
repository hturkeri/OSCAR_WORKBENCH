"""kenar_olcum.py: kenar cevresi (keskin kenara < K yerel hucre boyu) ve tum ag kalite olcumu, OpenFOAM polyMesh uzerinde.

Kullanim:
  python3 -I bench/kenar_olcum.py <case> [--edges <case_for_edges>] [--k 3] [--fa 40] [--checkmesh] [--pah <c_mm>]
          [--layers cellLayer.txt] [--json]

- <case>: OpenFOAM case dizini (constant/polyMesh; ascii veya ikili). Birim: metre (mm'ye cevrilir, --scale 1000).
- Keskin kenarlar: sinir yuzlerinin dihedral acisi > fa (featureAngle) olan sinir kenarlari (--edges verilirse o ag
  uzerinden; ayni geometrinin asamalari icin son agi verin).  Yerel boy h: kenarin komsu sinir yuzlerinin alaninin
  karekoku.  Kenar cevresi: hucre merkezinin en yakin kenar ornegine uzakligi < k * h.
- Hucre metrikleri: non-ortho (yuz max), skewness (OpenFOAM), OQ (polyMesher/Fluent tanimi: min_yuz(q1,q2)),
  hacim orani (yuz), en-boy (hucre: V^(1/3) / en kisa normal yukseklik yerine hucre yuzlerinden min |A.d|/|A||d|).
- --checkmesh: checkMesh -allGeometry -allTopology calistirilir; lowQualityTetFaces / nonOrthoFaces / skewFaces
  kumelerinin kenar cevresindeki sayisi.
- --pah c: Ø40x60 pahli silindir icin duvar noktalarinin CAD profiline uzakligi ve keskin kenar Hausdorff uzakligi.
"""
import argparse, json, os, re, shutil, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from pmgui import foam_binary  # noqa: E402


def _ascii_list(fn):
    d = open(fn, 'rb').read()
    i = d.find(b'}', d.find(b'FoamFile'))
    m = re.compile(rb'\s*(?://[^\n]*\n\s*)*(\d+)\s*\(').match(d, i + 1)
    n = int(m.group(1))
    return n, d[m.end():d.rfind(b')')]


def read_mesh(case):
    if foam_binary.is_binary_polymesh(case):
        m = foam_binary.read_binary_polymesh(case)
        P = m['points'].astype(float)
        off = m['offsets'].astype(np.int64)
        conn = m['conn'].astype(np.int64)
        own = m['owner'].astype(np.int64)
        nei = m['neighbour'].astype(np.int64)
        patches = [(q['name'], q['startFace'], q['nFaces']) for q in m['patches']]
        return P, off, conn, own, nei, patches
    d = foam_binary._resolve(case)
    n, b = _ascii_list(os.path.join(d, 'points'))
    P = np.array(b.replace(b'(', b' ').replace(b')', b' ').split(), float).reshape(-1, 3)
    n, b = _ascii_list(os.path.join(d, 'faces'))
    tok = np.array(re.sub(rb'[()]', b' ', b).split(), np.int64)
    sizes = []; conn = []; i = 0
    while i < len(tok):
        k = tok[i]; sizes.append(k); conn.append(tok[i + 1:i + 1 + k]); i += 1 + k
    off = np.concatenate([[0], np.cumsum(sizes)]); conn = np.concatenate(conn)
    own = np.array(_ascii_list(os.path.join(d, 'owner'))[1].split(), np.int64)
    nei = np.array(_ascii_list(os.path.join(d, 'neighbour'))[1].split(), np.int64)
    txt = open(os.path.join(d, 'boundary')).read()
    patches = [(nm, int(re.search(r'startFace\s+(\d+)', body).group(1)), int(re.search(r'nFaces\s+(\d+)', body).group(1)))
               for nm, body in re.findall(r'(\w+)\s*\{([^}]*)\}', txt[txt.find('(') + 1:])]
    return P, off, conn, own, nei, patches


def face_geom(P, off, conn):
    nf = len(off) - 1; cnt = np.diff(off)
    fid = np.repeat(np.arange(nf), cnt)
    X = P[conn]
    avg = np.zeros((nf, 3)); np.add.at(avg, fid, X); avg /= cnt[:, None]
    nxt = np.arange(len(conn)) + 1; nxt[off[1:] - 1] = off[:-1]
    X2 = P[conn[nxt]]
    cr = 0.5 * np.cross(X - avg[fid], X2 - avg[fid])
    A = np.zeros((nf, 3)); np.add.at(A, fid, cr)
    a = np.linalg.norm(cr, axis=1)
    C = np.zeros((nf, 3)); np.add.at(C, fid, (X + X2 + avg[fid]) / 3 * a[:, None])
    w = np.zeros(nf); np.add.at(w, fid, a)
    C /= np.maximum(w, 1e-300)[:, None]
    return A, C, fid


def cell_geom(A, Cf, own, nei, nc):
    nI = len(nei)
    est = np.zeros((nc, 3)); n = np.zeros(nc)
    np.add.at(est, own, Cf); np.add.at(n, own, 1); np.add.at(est, nei, Cf[:nI]); np.add.at(n, nei, 1)
    est /= n[:, None]
    V = np.zeros(nc); Cc = np.zeros((nc, 3))
    pv = (A * (Cf - est[own])).sum(1) / 3; pc = 0.75 * Cf + 0.25 * est[own]
    np.add.at(V, own, pv); np.add.at(Cc, own, pc * pv[:, None])
    pv = -(A[:nI] * (Cf[:nI] - est[nei])).sum(1) / 3; pc = 0.75 * Cf[:nI] + 0.25 * est[nei]
    np.add.at(V, nei, pv); np.add.at(Cc, nei, pc * pv[:, None])
    Cc /= np.where(np.abs(V) > 1e-300, V, 1e-300)[:, None]
    return V, Cc


def measure(case, scale=1000.0, edges_case=None, k=3.0, fa=40.0, layers=None, checkmesh=False, pah=None):
    P, off, conn, own, nei, patches = read_mesh(case)
    P = P * scale
    nF = len(off) - 1; nI = len(nei); nc = int(max(own.max(), nei.max() if nI else 0)) + 1
    A, Cf, fid = face_geom(P, off, conn)
    V, Cc = cell_geom(A, Cf, own, nei, nc)
    Am = np.linalg.norm(A, axis=1) + 1e-300
    # internal faces
    o, nb = own[:nI], nei
    d = Cc[nb] - Cc[o]; S = A[:nI]
    dm = np.linalg.norm(d, axis=1) + 1e-300
    cosang = (d * S).sum(1) / (dm * Am[:nI])
    no = np.degrees(np.arccos(np.clip(cosang, -1, 1)))
    # skewness (OpenFOAM primitiveMeshTools)
    cell = own
    Cpf = Cf - Cc[cell]
    nrm = A / Am[:, None]
    dd = np.zeros((nF, 3)); dd[:nI] = d
    dd[nI:] = nrm[nI:] * (nrm[nI:] * Cpf[nI:]).sum(1)[:, None]
    sv = Cpf - ((A * Cpf).sum(1) / ((A * dd).sum(1) + 1e-300))[:, None] * dd
    svh = sv / (np.linalg.norm(sv, axis=1) + 1e-300)[:, None]
    fd = np.where(np.arange(nF) < nI, 0.2, 0.4) * np.linalg.norm(dd, axis=1)
    np.maximum.at(fd, fid, np.abs((svh[fid] * (P[conn] - Cf[fid])).sum(1)))
    sk = np.linalg.norm(sv, axis=1) / (fd + 1e-300)
    # orthogonal quality per cell: min over faces of q1 (A.d_f) and q2 (A.d_n)
    q1o = (A * (Cf - Cc[own])).sum(1) / (Am * (np.linalg.norm(Cf - Cc[own], axis=1) + 1e-300))
    oq = np.full(nc, 1.0)
    np.minimum.at(oq, own, q1o)
    q1n = -(A[:nI] * (Cf[:nI] - Cc[nb])).sum(1) / (Am[:nI] * (np.linalg.norm(Cf[:nI] - Cc[nb], axis=1) + 1e-300))
    np.minimum.at(oq, nb, q1n)
    q2 = cosang
    np.minimum.at(oq, o, q2); np.minimum.at(oq, nb, q2)
    vr = np.maximum(V[o] / V[nb], V[nb] / V[o])
    nocell = np.zeros(nc); np.maximum.at(nocell, o, no); np.maximum.at(nocell, nb, no)
    skcell = np.zeros(nc); np.maximum.at(skcell, own, sk); np.maximum.at(skcell, nb, sk[:nI])
    vrcell = np.ones(nc); np.maximum.at(vrcell, o, vr); np.maximum.at(vrcell, nb, vr)
    # cell aspect: largest / smallest extent proxy = (sum |A|) * h / V ... use V^(1/3) and the smallest cell height
    # (twice the smallest distance from the cell centre to a face plane)
    hgt = np.abs((A * (Cf - Cc[own])).sum(1)) / Am
    hmin = np.full(nc, 1e300); np.minimum.at(hmin, own, hgt)
    hgtn = np.abs((A[:nI] * (Cf[:nI] - Cc[nb])).sum(1)) / Am[:nI]; np.minimum.at(hmin, nb, hgtn)
    hcell = np.cbrt(np.maximum(V, 1e-300))
    asp = hcell / (2 * hmin)
    # feature edges
    E = edges_case or case
    if E != case:
        PE, offE, connE, ownE, neiE, _ = read_mesh(E); PE = PE * scale
        AE, _, _ = face_geom(PE, offE, connE)
    else:
        PE, offE, connE, ownE, neiE, AE = P, off, conn, own, nei, A
    samp, hs = feature_samples(PE, offE, connE, len(neiE), AE, fa)
    from scipy.spatial import cKDTree
    res = dict(case=case, cells=int(nc), faces=int(nF))
    if len(samp):
        T = cKDTree(samp[:, :3])
        dist, j = T.query(Cc)
        near = dist < k * hs[j]
    else:
        near = np.zeros(nc, bool)
    lay = None
    if layers and os.path.exists(layers):
        lay = np.loadtxt(layers, dtype=int)
        if len(lay) != nc: lay = None
    P_ = np.percentile
    def stats(mask, tag):
        fm = mask[o] | mask[nb]
        r = {}
        r['n'] = int(mask.sum())
        if not mask.any(): return r
        r['no p95/max'] = [round(float(P_(no[fm], 95)), 2), round(float(no[fm].max()), 2)] if fm.any() else [0, 0]
        fs = np.zeros(nF, bool); fs[:nI] = fm; fs[nI:] = mask[own[nI:]]
        r['sk p95/max'] = [round(float(P_(sk[fs], 95)), 3), round(float(sk[fs].max()), 3)]
        r['oq min/p1'] = [round(float(oq[mask].min()), 4), round(float(P_(oq[mask], 1)), 4)]
        r['oq<0.2/<0.3'] = [int((oq[mask] < 0.2).sum()), int((oq[mask] < 0.3).sum())]
        r['vr p95/max'] = [round(float(P_(vr[fm], 95)), 2), round(float(vr[fm].max()), 2)] if fm.any() else [0, 0]
        r['asp p95/max'] = [round(float(P_(asp[mask], 95)), 2), round(float(asp[mask].max()), 2)]
        r['Vmin'] = float('%.3g' % V[mask].min())
        return r
    res['tum'] = stats(np.ones(nc, bool), 'tum')
    res['kenar'] = stats(near, 'kenar')
    if lay is not None:
        res['kenar_BL'] = stats(near & (lay > 0), 'kbl'); res['kenar_cekirdek'] = stats(near & (lay == 0), 'kc')
    # wall faces with more than one wall face on their cell (planar cuts of a wall polygon)
    wall = np.arange(nI, nF)
    cntw = np.bincount(own[wall], minlength=nc)
    res['duvar_yuzu'] = int(len(wall)); res['iki+duvar_yuzlu_hucre_fazlasi'] = int((cntw[cntw > 1] - 1).sum())
    if lay is not None:
        res['katmansiz_duvar_yuzu(hucre katman 0)'] = int((lay[own[wall]] == 0).sum())
    if checkmesh:
        res.update(run_checkmesh(case, near, own, nei, nI, lay))
    if pah is not None:  # fidelity: the sharp edges of THIS mesh (not of --edges)
        own_samp = samp if E == case else feature_samples(P, off, conn, nI, A, fa)[0]
        res.update(pah_fidelity(P, off, conn, nI, pah, own_samp))
    res['_near'] = near
    return res


def feature_samples(P, off, conn, nI, A, fa):
    nF = len(off) - 1
    bf = np.arange(nI, nF)
    cnt = np.diff(off)[bf]
    fidb = np.repeat(bf, cnt)
    starts = off[bf]
    idx = np.concatenate([np.arange(s, s + c) for s, c in zip(starts, cnt)])
    nxt = idx + 1
    ends = np.repeat(starts + cnt, cnt)
    nxt[nxt == ends] = np.repeat(starts, cnt)[nxt == ends]
    a, b = conn[idx], conn[nxt]
    key = np.minimum(a, b) * (len(P) + 1) + np.maximum(a, b)
    order = np.argsort(key, kind='stable')
    ks = key[order]
    same = ks[1:] == ks[:-1]
    i1 = order[:-1][same]; i2 = order[1:][same]
    n1 = A[fidb[i1]]; n2 = A[fidb[i2]]
    c = (n1 * n2).sum(1) / (np.linalg.norm(n1, axis=1) * np.linalg.norm(n2, axis=1) + 1e-300)
    feat = c < np.cos(np.radians(fa))
    ea, eb = a[i1][feat], b[i1][feat]
    h = np.sqrt(0.5 * (np.linalg.norm(n1[feat], axis=1) + np.linalg.norm(n2[feat], axis=1)))
    if not len(ea): return np.zeros((0, 3)), np.zeros(0)
    t = np.linspace(0, 1, 5)
    S = (P[ea][:, None, :] * (1 - t)[None, :, None] + P[eb][:, None, :] * t[None, :, None]).reshape(-1, 3)
    H = np.repeat(h, len(t))
    return S, H


def read_set(fn):
    if not os.path.exists(fn): return np.zeros(0, int)
    n, b = _ascii_list(fn)
    return np.array(b.split(), int) if n else np.zeros(0, int)


def run_checkmesh(case, near, own, nei, nI, lay):
    sysd = os.path.join(case, 'system')
    if not os.path.isdir(sysd): shutil.copytree('/tmp/oc/case/system', sysd)
    sets = os.path.join(case, 'constant', 'polyMesh', 'sets')
    shutil.rmtree(sets, ignore_errors=True)
    out = subprocess.run(['bash', '-c', 'source /usr/share/openfoam/etc/bashrc >/dev/null 2>&1; checkMesh -allTopology -allGeometry -case "%s"' % case],
                         capture_output=True, text=True).stdout
    r = {}
    m = re.search(r'Number of faces with poor decomposition tet[^:]*:\s*(\d+)|\*\*\*Error in face tets: (\d+)', out)
    ft = read_set(os.path.join(sets, 'lowQualityTetFaces'))
    r['cm_facetet'] = int(len(ft))
    fn = np.zeros(len(ft), bool)
    for i, f in enumerate(ft):
        fn[i] = near[own[f]] or (f < nI and near[nei[f]])
    r['cm_facetet_kenarda'] = int(fn.sum())
    if lay is not None and len(ft):
        isbl = np.array([lay[own[f]] > 0 or (f < nI and lay[nei[f]] > 0) for f in ft])
        r['cm_facetet_BL_komsulu'] = int(isbl.sum())
    for nm, key in (('nonOrthoFaces', 'cm_nonortho'), ('skewFaces', 'cm_skew'), ('concaveFaces', 'cm_concave'), ('wrongOrientedFaces', 'cm_wrong')):
        s = read_set(os.path.join(sets, nm)); r[key] = int(len(s))
    mm = re.search(r'Max skewness = ([\d.e+-]+)', out); r['cm_maxskew'] = float(mm.group(1)) if mm else None
    mm = re.search(r'Mesh non-orthogonality Max: ([\d.e+-]+)', out); r['cm_maxno'] = float(mm.group(1)) if mm else None
    r['cm_ok'] = 'Mesh OK' in out
    mm = re.search(r'Number of severely non-orthogonal[^\n]*', out)
    r['cm_failed'] = re.findall(r'Failed (\d+) mesh checks', out)
    return r


def pah_profile(c, R=20.0, H=60.0):
    return np.array([[0, 0], [R - c, 0], [R, c], [R, H - c], [R - c, H], [0, H]], float)


def seg_dist(q, pr):
    best = np.full(len(q), np.inf)
    for i in range(len(pr) - 1):
        a, b = pr[i], pr[i + 1]; ab = b - a
        t = np.clip(((q - a) @ ab) / (ab @ ab), 0, 1)
        best = np.minimum(best, np.linalg.norm(q - (a + t[:, None] * ab), axis=1))
    return best


def pah_fidelity(P, off, conn, nI, c, samp):
    nF = len(off) - 1
    wp = np.unique(conn[off[nI]:off[nF]])
    X = P[wp]
    rz = np.c_[np.hypot(X[:, 0], X[:, 1]), X[:, 2]]
    dw = seg_dist(rz, pah_profile(c))
    # CAD sharp edges (circles) -> distance to the nearest mesh feature edge sample (Hausdorff CAD -> mesh)
    from scipy.spatial import cKDTree
    th = np.linspace(0, 2 * np.pi, 720, endpoint=False)
    T = cKDTree(samp[:, :3]) if len(samp) else None
    hd = []
    for (r, z) in ((20 - c, 0), (20, c), (20, 60 - c), (20 - c, 60)):
        Q = np.c_[r * np.cos(th), r * np.sin(th), np.full_like(th, z)]
        hd.append(round(float(T.query(Q)[0].max()), 4) if T is not None else None)
    return {'duvar_CAD_uzaklik p99/max': [round(float(np.percentile(dw, 99)), 5), round(float(dw.max()), 5)],
            'keskin_kenar_Hausdorff(4 cember)': hd}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('case'); ap.add_argument('--edges'); ap.add_argument('--k', type=float, default=3)
    ap.add_argument('--fa', type=float, default=40); ap.add_argument('--scale', type=float, default=1000)
    ap.add_argument('--layers'); ap.add_argument('--checkmesh', action='store_true'); ap.add_argument('--pah', type=float)
    a = ap.parse_args()
    r = measure(a.case, a.scale, a.edges, a.k, a.fa, a.layers, a.checkmesh, a.pah)
    r.pop('_near')
    print(json.dumps(r))


if __name__ == '__main__':
    main()
