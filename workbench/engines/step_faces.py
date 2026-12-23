"""STEP'teki adlı yüzleri (ADVANCED_FACE('ad', ...)) polyMesher/Gmsh yüz numaralarına geometrik olarak eşler.

Neden: Gmsh STEP okurken alt şekil (yüz) adlarını içe aktarmaz; polyMesher'ın `patch ... label` anahtarı bu yüzden
persistCAD'in STEP'e yazdığı adlandırılmış seçimleri göremez. Burada STEP metni ayrıştırılır, her adlı yüzün analitik
yüzeyi (düzlem, silindir, koni, küre, torus) ve sınır eğrilerinden bir sınır kutusu çıkarılır; `polyMesher --tessellate`
ile yazılan cad.vtk'deki her Gmsh yüzünün düğümleri bu yüzeyin üzerinde ve kutunun içindeyse yüz o ada atanır.

Analitik yüzeyler (düzlem, silindir, koni, küre, torus) kapalı formda; B-spline / rasyonel B-spline (NURBS) yüzeyler
örneklenmiş nokta bulutuyla eşlenir. Karmaşık STEP varlıkları (`#n = ( BOUNDED_CURVE() B_SPLINE_CURVE(...) ... );`)
bileşenlerine ayrılarak okunur.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np

_ENT = re.compile(r"#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*;\s*$", re.S)
_CPLX = re.compile(r"#(\d+)\s*=\s*\((.*)\)\s*;\s*$", re.S)        # karmaşık varlık: #n = ( A(..) B(..) ... );
_PART = re.compile(r"\s*([A-Z0-9_]+)\s*\(")


def _complex_parts(body: str) -> dict[str, str]:
    """'BOUNDED_CURVE() B_SPLINE_CURVE(7,(#1,#2),...) ...' -> {ad: argüman metni}."""
    parts: dict[str, str] = {}
    i, n = 0, len(body)
    while i < n:
        m = _PART.match(body, i)
        if not m:
            break
        name, k, depth, q = m.group(1), m.end(), 1, False
        start = k
        while k < n and depth:
            ch = body[k]
            if q:
                q = ch != "'"
            elif ch == "'":
                q = True
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            k += 1
        parts[name] = body[start:k - 1]
        i = k
    return parts


# --------------------------------------------------------------------------------------------- STEP ayrıştırma
def _split_args(s: str) -> list[str]:
    """Üst düzey virgülle ayrılmış argümanlar (parantez ve tırnak içini korur)."""
    out, depth, cur, q = [], 0, [], False
    for ch in s:
        if q:
            cur.append(ch)
            if ch == "'":
                q = False
            continue
        if ch == "'":
            q = True
            cur.append(ch)
        elif ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        out.append("".join(cur).strip())
    return out


def _refs(s: str) -> list[int]:
    return [int(x) for x in re.findall(r"#(\d+)", s)]


def _num(s: str) -> float:
    return float(s.replace("D", "E"))


def _nums(s: str) -> list[float]:
    return [_num(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:[EeDd][-+]?\d+)?", s)]


def parse_step(text: str) -> dict[int, tuple[str, str]]:
    data = text.split("DATA;", 1)[-1]
    ents: dict[int, tuple[str, str]] = {}
    for stmt in data.split(";"):
        stmt = stmt.strip().replace("\n", " ").replace("\r", " ")
        m = _ENT.match(stmt + ";")
        if m:
            ents[int(m.group(1))] = (m.group(2), m.group(3))
            continue
        m = _CPLX.match(stmt + ";")
        if m:
            ents[int(m.group(1))] = ("COMPLEX", m.group(2))
    return ents


class _Step:
    def __init__(self, text: str):
        self.e = parse_step(text)

    def args(self, i: int) -> list[str]:
        return _split_args(self.e[i][1])

    def parts(self, i: int) -> dict[str, str]:
        return _complex_parts(self.e[i][1]) if self.e[i][0] == "COMPLEX" else {}

    def _ctrl_grid(self, txt: str) -> np.ndarray:
        """((#1,#2),(#3,#4)) -> (nu, nv, 3) kontrol noktaları."""
        rows = _split_args(txt.strip()[1:-1])
        return np.array([[self.point(p) for p in _refs(r)] for r in rows], dtype=float)

    def nurbs_surface(self, i: int) -> dict | None:
        """B_SPLINE_SURFACE_WITH_KNOTS (basit) ya da karmaşık (rasyonel) B-spline yüzeyini örnekler."""
        t = self.e[i][0]
        w = None
        if t == "B_SPLINE_SURFACE_WITH_KNOTS":
            a = self.args(i)       # ('',du,dv,((P)),form,uc,vc,si,(um),(vm),(uk),(vk),spec)
            du, dv, ctrl = int(a[1]), int(a[2]), self._ctrl_grid(a[3])
            um, vm, uk, vk = (_nums(x) for x in a[8:12])
        elif t == "COMPLEX":
            p = self.parts(i)
            if "B_SPLINE_SURFACE" not in p or "B_SPLINE_SURFACE_WITH_KNOTS" not in p:
                return None
            b = _split_args(p["B_SPLINE_SURFACE"])              # (du,dv,((P)),form,uc,vc,si)
            du, dv, ctrl = int(b[0]), int(b[1]), self._ctrl_grid(b[2])
            k = _split_args(p["B_SPLINE_SURFACE_WITH_KNOTS"])   # ((um),(vm),(uk),(vk),spec)
            um, vm, uk, vk = (_nums(x) for x in k[:4])
            if "RATIONAL_B_SPLINE_SURFACE" in p:
                wt = _split_args(p["RATIONAL_B_SPLINE_SURFACE"])[0].strip()[1:-1]
                w = np.array([_nums(r) for r in _split_args(wt)], dtype=float)
        else:
            return None
        U = np.repeat(uk, [int(x) for x in um])
        V = np.repeat(vk, [int(x) for x in vm])
        nu, nv = ctrl.shape[0], ctrl.shape[1]
        if w is None or w.shape != (nu, nv):
            w = np.ones((nu, nv))
        ns = 41
        us = np.linspace(U[du], U[len(U) - du - 1], ns)
        vs = np.linspace(V[dv], V[len(V) - dv - 1], ns)
        Bu, Bv = _basis(U, du, nu, us), _basis(V, dv, nv, vs)         # (ns, nu), (ns, nv)
        num = np.einsum("ai,bj,ijk->abk", Bu, Bv, ctrl * w[..., None])
        den = np.einsum("ai,bj,ij->ab", Bu, Bv, w)[..., None]
        P = num / den                                                  # (ns, ns, 3)
        N = np.cross(np.gradient(P, axis=0), np.gradient(P, axis=1))
        ln = np.linalg.norm(N, axis=2, keepdims=True)
        N = np.divide(N, ln, out=np.zeros_like(N), where=ln > 0)
        h = float(max(np.linalg.norm(np.diff(P, axis=0), axis=2).max(),
                      np.linalg.norm(np.diff(P, axis=1), axis=2).max()))
        return {"kind": "samples", "P": P.reshape(-1, 3), "N": N.reshape(-1, 3), "h": h}

    def point(self, i: int) -> np.ndarray:
        t, a = self.e[i]
        if t == "VERTEX_POINT":
            return self.point(_refs(self.args(i)[1])[0])
        return np.array(_nums(self.args(i)[1])[:3], dtype=float)          # CARTESIAN_POINT('',(x,y,z))

    def direction(self, i: int) -> np.ndarray:
        v = np.array(_nums(self.args(i)[1])[:3], dtype=float)              # DIRECTION('',(x,y,z))
        n = np.linalg.norm(v)
        return v / n if n > 0 else v

    def axis2(self, i: int) -> tuple[np.ndarray, np.ndarray]:
        a = self.args(i)                                                    # AXIS2_PLACEMENT_3D('',P,Z,X)
        o = self.point(_refs(a[1])[0])
        z = self.direction(_refs(a[2])[0]) if a[2].strip() != "$" else np.array([0.0, 0, 1])
        return o, z

    def surface(self, i: int) -> dict | None:
        t = self.e[i][0]
        if t in ("COMPLEX", "B_SPLINE_SURFACE_WITH_KNOTS"):
            try:
                return self.nurbs_surface(i)
            except (ValueError, IndexError, KeyError):
                return None
        a = self.args(i)
        if t == "PLANE":
            o, z = self.axis2(_refs(a[1])[0])
            return {"kind": "plane", "o": o, "n": z}
        if t == "CYLINDRICAL_SURFACE":
            o, z = self.axis2(_refs(a[1])[0])
            return {"kind": "cylinder", "o": o, "z": z, "r": _num(a[2])}
        if t == "CONICAL_SURFACE":
            o, z = self.axis2(_refs(a[1])[0])
            return {"kind": "cone", "o": o, "z": z, "r": _num(a[2]), "ang": _num(a[3])}
        if t == "SPHERICAL_SURFACE":
            o, _z = self.axis2(_refs(a[1])[0])
            return {"kind": "sphere", "o": o, "r": _num(a[2])}
        if t == "TOROIDAL_SURFACE":
            o, z = self.axis2(_refs(a[1])[0])
            return {"kind": "torus", "o": o, "z": z, "R": _num(a[2]), "r": _num(a[3])}
        return None

    def edge_points(self, edge_curve: int) -> list[np.ndarray]:
        """Sınır kutusu için kenar noktaları: köşeler + çember/elips için merkez ± yarıçap."""
        a = self.args(edge_curve)                                           # EDGE_CURVE('',V1,V2,C,sense)
        r = _refs(",".join(a[1:4]))
        pts = [self.point(r[0]), self.point(r[1])]
        c = r[2]
        while self.e[c][0] in ("SURFACE_CURVE", "SEAM_CURVE", "INTERSECTION_CURVE"):   # 3B eğriye in
            c = _refs(self.args(c)[1])[0]
        ct = self.e[c][0]
        if ct == "COMPLEX":
            p = self.parts(c)
            if "B_SPLINE_CURVE" in p:                                   # (deg,(P),form,closed,si)
                for q in _refs(_split_args(p["B_SPLINE_CURVE"])[1]):
                    pts.append(self.point(q))
            return pts
        ca = self.args(c)
        if ct == "CIRCLE":
            o, _z = self.axis2(_refs(ca[1])[0])
            rad = _num(ca[2])
            pts += [o + rad * np.array(d) for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
        elif ct == "ELLIPSE":
            o, _z = self.axis2(_refs(ca[1])[0])
            rad = max(_num(ca[2]), _num(ca[3]))
            pts += [o + rad * np.array(d) for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
        elif ct in ("B_SPLINE_CURVE_WITH_KNOTS", "B_SPLINE_CURVE", "RATIONAL_B_SPLINE_CURVE"):
            for p in _refs(ca[2]):
                pts.append(self.point(p))
        return pts

    def named_faces(self) -> list[dict]:
        out = []
        for i, (t, raw) in self.e.items():
            if t != "ADVANCED_FACE":
                continue
            a = _split_args(raw)
            name = a[0].strip().strip("'")
            if not name:
                continue
            surf = self.surface(_refs(a[2])[0])
            pts = []
            for b in _refs(a[1]):                                          # FACE_BOUND / FACE_OUTER_BOUND
                loop = _refs(self.args(b)[1])[0]                            # EDGE_LOOP
                for oe in _refs(self.args(loop)[1]):                        # ORIENTED_EDGE('',*,*,EC,s)
                    ec = _refs(self.args(oe)[3])[0]
                    pts += self.edge_points(ec)
            out.append({"name": name, "surface": surf, "bbox": (np.min(pts, axis=0), np.max(pts, axis=0)) if pts else None,
                        "step_id": i})
        return out


def _basis(knots: np.ndarray, deg: int, n: int, ts: np.ndarray) -> np.ndarray:
    """Cox-de Boor: (len(ts), n) B-spline temel fonksiyonları."""
    knots = np.asarray(knots, dtype=float)
    m = len(knots) - 1
    B = np.zeros((len(ts), m))
    for i in range(m):
        B[:, i] = (knots[i] <= ts) & (ts < knots[i + 1])
    last = np.nonzero(knots[:-1] < knots[1:])[0][-1]                    # t = son düğüm: son açık aralığa
    B[ts >= knots[-1], :] = 0.0
    B[ts >= knots[-1], last] = 1.0
    for d in range(1, deg + 1):
        Bn = np.zeros((len(ts), m - d))
        for i in range(m - d):
            a = knots[i + d] - knots[i]
            b = knots[i + d + 1] - knots[i + 1]
            if a > 0:
                Bn[:, i] += (ts - knots[i]) / a * B[:, i]
            if b > 0:
                Bn[:, i] += (knots[i + d + 1] - ts) / b * B[:, i + 1]
        B = Bn
    return B[:, :n]


def _nearest(samples: np.ndarray, p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Her p noktası için en yakın örnek: (uzaklık, örnek indisi)."""
    d2 = ((p[:, None, :] - samples[None, :, :]) ** 2).sum(axis=2)
    j = d2.argmin(axis=1)
    return np.sqrt(d2[np.arange(len(p)), j]), j


# --------------------------------------------------------------------------------------------- eşleme
def _dist(surf: dict, p: np.ndarray) -> np.ndarray:
    k = surf["kind"]
    if k == "samples":
        return _nearest(surf["P"], p)[0]
    if k == "plane":
        return np.abs((p - surf["o"]) @ surf["n"])
    if k in ("cylinder", "cone", "torus"):
        d = p - surf["o"]
        h = d @ surf["z"]
        rad = np.linalg.norm(d - np.outer(h, surf["z"]), axis=1)
        if k == "cylinder":
            return np.abs(rad - surf["r"])
        if k == "cone":
            return np.abs(rad - (surf["r"] + h * math.tan(surf["ang"]))) * math.cos(surf["ang"])
        return np.abs(np.hypot(rad - surf["R"], h) - surf["r"])
    if k == "sphere":
        return np.abs(np.linalg.norm(p - surf["o"], axis=1) - surf["r"])
    return np.full(len(p), np.inf)


def read_cad_vtk(path: str | Path):
    """polyMesher'ın ASCII cad.vtk'si: (noktalar, üçgenler, üçgen başına yüz numarası)."""
    lines = Path(path).read_text(encoding="ascii", errors="replace").split("\n")
    i = next(k for k, l in enumerate(lines) if l.startswith("POINTS"))
    n = int(lines[i].split()[1])
    pts = np.array([[float(x) for x in l.split()] for l in lines[i + 1:i + 1 + n]])
    j = next(k for k, l in enumerate(lines) if l.startswith("POLYGONS"))
    m = int(lines[j].split()[1])
    tris = np.array([[int(x) for x in l.split()[1:4]] for l in lines[j + 1:j + 1 + m]])
    k = next(q for q, l in enumerate(lines) if l.startswith("SCALARS face"))
    face = np.array([int(l) for l in lines[k + 2:k + 2 + m]])
    return pts, tris, face


def _normal(surf: dict, p: np.ndarray) -> np.ndarray | None:
    """Yüzeyin p noktalarındaki birim normali (yön işaretsiz kullanılır)."""
    k = surf["kind"]
    if k == "samples":
        return surf["N"][_nearest(surf["P"], p)[1]]
    if k == "plane":
        return np.tile(surf["n"], (len(p), 1))
    d = p - surf["o"]
    if k == "sphere":
        n = d
    elif k in ("cylinder", "cone", "torus"):
        z = surf["z"]
        h = d @ z
        radial = d - np.outer(h, z)
        rl = np.linalg.norm(radial, axis=1, keepdims=True)
        radial = np.divide(radial, rl, out=np.zeros_like(radial), where=rl > 0)
        if k == "cylinder":
            n = radial
        elif k == "cone":
            n = radial * math.cos(surf["ang"]) - np.outer(np.full(len(p), math.sin(surf["ang"])), z)
        else:   # torus: tüp merkezinden noktaya
            c = surf["o"] + radial * surf["R"]
            n = p - c
    else:
        return None
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    return np.divide(n, ln, out=np.zeros_like(n), where=ln > 0)


def match_named_faces(step_text: str, pts: np.ndarray, tris: np.ndarray, face: np.ndarray,
                      tol_rel: float = 1e-4) -> tuple[dict[str, list[int]], list[str]]:
    """{ad: [gmsh yüz numaraları]}, uyarılar.

    Bir Gmsh yüzü bir ada şu üç koşulla aday olur: düğümleri adlı yüzün analitik yüzeyinde, sınır kutusunun içinde ve
    üçgen normalleri yüzey normaline paralel (düğüm testi tek başına yetmez: kaba görüntü üçgenlemesinde bir diskin
    bütün düğümleri çevredeki çemberdedir, yani komşu silindirin de üzerindedir). Birden çok aday ad varsa normal
    uyumu en yüksek olan seçilir."""
    st = _Step(step_text)
    named = st.named_faces()
    diag = float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0))) if len(pts) else 1.0
    tol = max(diag * tol_rel, 1e-6)
    a, b, c = pts[tris[:, 0]], pts[tris[:, 1]], pts[tris[:, 2]]
    tn = np.cross(b - a, c - a)
    area = np.linalg.norm(tn, axis=1)
    tn = np.divide(tn, area[:, None], out=np.zeros_like(tn), where=area[:, None] > 0)
    cen = (a + b + c) / 3.0
    faces = [int(f) for f in np.unique(face)]
    best: dict[int, tuple[float, str]] = {}
    warn: list[str] = []
    seen_any: set[str] = set()
    for nf in named:
        if nf["surface"] is None:
            warn.append(f"'{nf['name']}': yüzey türü desteklenmiyor (B-spline vb.), eşlenmedi")
            continue
        lo, hi = nf["bbox"] if nf["bbox"] is not None else (None, None)
        for f in faces:
            sel = face == f
            nodes = pts[np.unique(tris[sel].ravel())]
            if lo is not None and (np.any(nodes < lo - 10 * tol) or np.any(nodes > hi + 10 * tol)):
                continue
            stol = 10 * tol + (0.75 * nf["surface"]["h"] if nf["surface"]["kind"] == "samples" else 0.0)
            if not np.all(_dist(nf["surface"], nodes) < stol):
                continue
            sn = _normal(nf["surface"], cen[sel])
            w = area[sel]
            if sn is None or w.sum() <= 0:
                score = 0.5
            else:
                score = float(np.sum(np.abs(np.einsum("ij,ij->i", tn[sel], sn)) * w) / w.sum())
            if score < 0.8:                       # normaller uyuşmuyor: başka yüz (ör. silindir kenarındaki disk)
                continue
            seen_any.add(nf["name"])
            if f not in best or score > best[f][0] + 1e-9:
                if f in best:
                    warn.append(f"yüz {f}: '{best[f][1]}' yerine daha iyi uyan '{nf['name']}' seçildi")
                best[f] = (score, nf["name"])
    result: dict[str, list[int]] = {}
    for f, (_s, n) in sorted(best.items()):
        result.setdefault(n, []).append(f)
    for nf in named:
        if nf["surface"] is not None and nf["name"] not in result:
            warn.append(f"'{nf['name']}': MiHAD Mesher yüzlerinde karşılığı bulunamadı")
    return result, warn
