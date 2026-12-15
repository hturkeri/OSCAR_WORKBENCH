"""Yanma odası çıkış sıcaklık profili: OTDF ve RTDF (OpenFOAM vakasından, saf Python + numpy).

Sonuçlar hücresinde ``"exit_profile": {...}`` ayarı varsa ``results_oscar`` bu modülü çağırır. Tanımlar (AeroJET
docs/06 §3.1; değiştirilmez):

* Çıkış düzlemi: ``outlet`` yaması (ayar: ``patch``). Sıcaklık: ``T`` alanı.
* T4 = çıkışta kütle debisi (``phi``) ağırlıklı ortalama T. ``phi`` yoksa alan ağırlıklı (günlüğe yazılır).
* T_max = çıkıştaki en yüksek yüz T'si; gürültüye karşı ayrıca %99.5 yüzdelik (debi ağırlıklı) ``Tmax_p995``.
* OTDF = (T_max − T4)/(T4 − T3); OTDF_p995 aynı formülle %99.5 yüzdelikten.
* Radyal profil: çıkış yamasının r_hub..r_tip aralığı ``n_r`` (20) eşit yükseklikli halkaya bölünür, her halkada
  debi ağırlıklı ortalama T̄(r) (sektörün tamamı, çevresel ortalama).
* RTDF = (max_r T̄(r) − T4)/(T4 − T3); r* = tepe halkasının göreli yüksekliği (r − r_hub)/(r_tip − r_hub).
* T3 = ``inlet`` yamasının debi ağırlıklı T'si (ayar: ``inlet_patch``) ya da ayardaki ``T3`` (K).
* Hedefler verilirse (``targets``: OTDF_max, RTDF_min, RTDF_max, ölçekler) MARGIN = en küçük normalize pay
  (pozitif = bütün hedefler sağlanıyor), optimizasyonun amacı olarak kullanılır.

Eksen: ``axis`` (varsayılan [1,0,0]) ve ``origin`` ([0,0,0]); r = eksene dik uzaklık.

Okuma: ASCII OpenFOAM (FoamStudio varsayılanı ``writeFormat ascii``, sıkıştırmasız). Paralel vakalar çözüm hücresinde
``reconstructPar -latestTime`` ile birleştirilir; bu modül son zaman dizinini okur. Binary ya da sıkıştırılmış dosya
açık bir hatayla reddedilir (sessizce yanlış sonuç verilmez).
"""
from __future__ import annotations

import csv
import math
import re
from pathlib import Path
from typing import Callable

import numpy as np


class ExitProfileError(RuntimeError):
    pass


# --------------------------------------------------------------------------- OpenFOAM ASCII okuma

def _text(path: Path) -> str:
    if not path.is_file():
        gz = path.with_name(path.name + ".gz")
        if gz.is_file():
            raise ExitProfileError(f"{gz.name}: sıkıştırılmış dosya desteklenmiyor (writeCompression off kullanın)")
        raise ExitProfileError(f"dosya yok: {path}")
    raw = path.read_bytes()
    head = raw[:2000].decode("latin-1")
    if re.search(r"format\s+binary", head):
        raise ExitProfileError(f"{path.name}: binary format desteklenmiyor (Çözüm ayarı writeFormat ascii olmalı)")
    t = raw.decode("latin-1")
    t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
    return re.sub(r"//[^\n]*", "", t)


def _body(t: str) -> str:
    """FoamFile başlığından sonraki kısım."""
    m = re.search(r"FoamFile\s*\{.*?\}", t, re.S)
    return t[m.end():] if m else t


def _list_after(t: str, pos: int = 0) -> tuple[str, int]:
    """pos'tan sonraki ``N ( ... )`` listesinin iç metni ve bitiş konumu (iç içe parantezli)."""
    m = re.compile(r"(\d+)\s*\(").search(t, pos)
    if not m:
        raise ExitProfileError("liste bulunamadı")
    i, depth = m.end(), 1
    while depth:
        c = t[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        i += 1
    return t[m.end():i - 1], i


def read_points(mesh: Path) -> np.ndarray:
    inner, _ = _list_after(_body(_text(mesh / "points")))
    v = np.array(re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", inner), float)
    return v.reshape(-1, 3)


def read_faces(mesh: Path) -> list[np.ndarray]:
    t = _text(mesh / "faces")
    b = _body(t)
    if re.search(r"class\s+faceCompactList", t):
        offs_in, end = _list_after(b)
        lab_in, _ = _list_after(b, end)
        offs = np.array(offs_in.split(), int)
        labs = np.array(lab_in.split(), int)
        return [labs[offs[i]:offs[i + 1]] for i in range(len(offs) - 1)]
    inner, _ = _list_after(b)
    return [np.array(f.split(), int) for f in re.findall(r"\d+\s*\(([^()]*)\)", inner)]


def read_owner(mesh: Path) -> np.ndarray:
    inner, _ = _list_after(_body(_text(mesh / "owner")))
    return np.array(inner.split(), int)


def read_boundary(mesh: Path) -> dict[str, dict]:
    inner, _ = _list_after(_body(_text(mesh / "boundary")))
    out = {}
    for name, blk in re.findall(r"(\w+)\s*\{([^{}]*)\}", inner):
        d = dict(re.findall(r"(\w+)\s+([^;]+);", blk))
        out[name] = {"type": d.get("type", ""), "nFaces": int(d["nFaces"]), "startFace": int(d["startFace"])}
    return out


def _scalar_values(spec: str, n: int) -> np.ndarray | None:
    spec = spec.strip()
    m = re.match(r"uniform\s+([-+\d.eE]+)", spec)
    if m:
        return np.full(n, float(m.group(1)))
    if spec.startswith("nonuniform"):
        inner, _ = _list_after(spec)
        v = np.array(inner.split(), float)
        if len(v) != n:
            raise ExitProfileError(f"değer sayısı {len(v)} != {n}")
        return v
    return None


def read_patch_field(time_dir: Path, field: str, patch: str, n: int) -> np.ndarray | None:
    """Yama değerleri (``value`` girdisi); yazılmamışsa None."""
    t = _body(_text(time_dir / field))
    bf = t[t.index("boundaryField"):]
    m = re.search(r"\b" + re.escape(patch) + r"\s*\{", bf)
    if not m:
        raise ExitProfileError(f"{field}: '{patch}' yaması boundaryField'da yok")
    i, depth = m.end(), 1
    while depth:
        depth += {"{": 1, "}": -1}.get(bf[i], 0)
        i += 1
    blk = bf[m.end():i - 1]
    vm = re.search(r"\bvalue\s+(uniform\s+[^;]+|nonuniform\s+List<scalar>\s*\d+\s*\(.*?\))\s*;", blk, re.S)
    return _scalar_values(vm.group(1), n) if vm else None


def read_internal(time_dir: Path, field: str) -> np.ndarray:
    t = _body(_text(time_dir / field))
    m = re.search(r"internalField\s+(uniform\s+[^;]+|nonuniform\s+List<scalar>\s*\d+\s*\(.*?\))\s*;", t, re.S)
    if not m:
        raise ExitProfileError(f"{field}: internalField okunamadı")
    if m.group(1).startswith("uniform"):
        return _scalar_values(m.group(1), 1)            # tek değer: her hücre aynı (dizinle çoğaltılır)
    inner, _ = _list_after(m.group(1))
    return np.array(inner.split(), float)


def latest_time(case: Path) -> Path:
    best = None
    for d in case.iterdir():
        try:
            tv = float(d.name)
        except ValueError:
            continue
        if d.is_dir() and tv > 0 and (d / "T").is_file() and (best is None or tv > best[0]):
            best = (tv, d)
    if best is None:
        raise ExitProfileError(f"T içeren zaman dizini yok: {case}")
    return best[1]


# --------------------------------------------------------------------------- geometri

def face_geometry(points: np.ndarray, faces: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """OpenFOAM yöntemi: yüz merkezi (üçgen yelpazesinin alan ağırlıklı merkezi) ve alan büyüklüğü."""
    C, A = np.zeros((len(faces), 3)), np.zeros(len(faces))
    for i, f in enumerate(faces):
        p = points[f]
        c0 = p.mean(0)
        q = np.roll(p, -1, axis=0)
        cr = np.cross(p - c0, q - c0)
        a = 0.5 * np.linalg.norm(cr, axis=1)
        tc = (p + q + c0) / 3.0
        s = a.sum()
        C[i] = (tc * a[:, None]).sum(0) / s if s > 0 else c0
        A[i] = s
    return C, A


# --------------------------------------------------------------------------- hesap

def _patch_data(case: Path, tdir: Path, mesh: Path, bnd: dict, patch: str, points, faces, owner, log):
    if patch not in bnd:
        raise ExitProfileError(f"'{patch}' yaması yok (yamalar: {', '.join(bnd)})")
    b = bnd[patch]
    sl = slice(b["startFace"], b["startFace"] + b["nFaces"])
    pf = faces[sl]
    C, A = face_geometry(points, pf)
    T = read_patch_field(tdir, "T", patch, b["nFaces"])
    if T is None:                                    # zeroGradient: yüz değeri = komşu hücre değeri
        Ti = read_internal(tdir, "T")
        T = np.full(b["nFaces"], Ti[0]) if len(Ti) == 1 else Ti[owner[sl]]
    w = None
    if (tdir / "phi").is_file():
        w = read_patch_field(tdir, "phi", patch, b["nFaces"])
    if w is None:
        log(f"UYARI: '{patch}' için phi yok; alan ağırlıklı ortalama kullanılıyor")
        w = A.copy()
    return C, A, T, np.abs(w), pf


def _wavg(v, w):
    return float((v * w).sum() / w.sum())


def _wpercentile(v, w, q):
    o = np.argsort(v)
    cw = np.cumsum(w[o]) / w.sum()
    return float(v[o][np.searchsorted(cw, q, side="left").clip(0, len(v) - 1)])


def compute(case: Path, settings: dict | None = None, log: Callable[[str], None] = lambda s: None,
            out_dir: Path | None = None) -> dict:
    """Vakadan OTDF/RTDF metrikleri. out_dir verilirse radyal profil ``exit_profile.csv`` yazılır."""
    st = dict(settings or {})
    case = Path(case)
    mesh = case / "constant" / "polyMesh"
    tdir = latest_time(case)
    points, faces, owner, bnd = read_points(mesh), read_faces(mesh), read_owner(mesh), read_boundary(mesh)
    axis = np.asarray(st.get("axis", [1.0, 0.0, 0.0]), float)
    axis /= np.linalg.norm(axis)
    origin = np.asarray(st.get("origin", [0.0, 0.0, 0.0]), float)

    def radius(X):
        v = X - origin
        return np.linalg.norm(v - np.outer(v @ axis, axis), axis=1)

    C, A, T, w, pf = _patch_data(case, tdir, mesh, bnd, st.get("patch", "outlet"), points, faces, owner, log)
    if "T3" in st:
        T3 = float(st["T3"])
    else:
        ip = st.get("inlet_patch", "inlet")
        Ci, Ai, Ti, wi, _ = _patch_data(case, tdir, mesh, bnd, ip, points, faces, owner, log)
        T3 = _wavg(Ti, wi)
    T4 = _wavg(T, w)
    if T4 - T3 <= 1.0:
        raise ExitProfileError(f"T4 - T3 = {T4 - T3:.3g} K: sıcaklık artışı yok (yanma yok ya da çözüm geçersiz)")
    Tmax = float(T.max())
    T995 = _wpercentile(T, w, 0.995)
    rise = T4 - T3
    # radyal halkalar: yamanın nokta yarıçap aralığı
    pr = radius(points[np.unique(np.concatenate(pf))])
    r_hub, r_tip = float(pr.min()), float(pr.max())
    n_r = int(st.get("n_r", 20))
    edges = np.linspace(r_hub, r_tip, n_r + 1)
    rc = radius(C)
    k = np.clip(np.searchsorted(edges, rc, side="right") - 1, 0, n_r - 1)
    prof = []
    for j in range(n_r):
        m = k == j
        if w[m].sum() > 0:
            prof.append((0.5 * (edges[j] + edges[j + 1]), _wavg(T[m], w[m]), float(w[m].sum() / w.sum()), int(m.sum())))
    if len(prof) < max(3, n_r // 2):
        raise ExitProfileError(f"radyal profilde yalnız {len(prof)} dolu halka var (ağ çok kaba ya da yama yanlış)")
    jpk = max(range(len(prof)), key=lambda i: prof[i][1])
    out = {"T3_cfd": T3, "T4_exit": T4, "Tmax_exit": Tmax, "Tmax_p995": T995,
           "OTDF": (Tmax - T4) / rise, "OTDF_p995": (T995 - T4) / rise,
           "RTDF": (prof[jpk][1] - T4) / rise, "r_peak": (prof[jpk][0] - r_hub) / (r_tip - r_hub),
           "exit_mdot": float(w.sum()), "exit_faces": int(len(T))}
    tg = st.get("targets")
    if tg:
        terms = []
        if "OTDF_max" in tg:
            terms.append((tg["OTDF_max"] - out["OTDF"]) / tg.get("OTDF_scale", 0.02))
        if "RTDF_min" in tg:
            terms.append((out["RTDF"] - tg["RTDF_min"]) / tg.get("RTDF_scale", 0.01))
        if "RTDF_max" in tg:
            terms.append((tg["RTDF_max"] - out["RTDF"]) / tg.get("RTDF_scale", 0.01))
        if terms:
            out["MARGIN"] = float(min(terms))
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        with open(out_dir / "exit_profile.csv", "w", newline="", encoding="utf-8") as fh:
            wr = csv.writer(fh)
            wr.writerow(["r", "r_rel", "T_mean", "mass_fraction", "faces"])
            for r, tm, mf, nf in prof:
                wr.writerow([f"{r:.6g}", f"{(r - r_hub) / (r_tip - r_hub):.4f}", f"{tm:.3f}", f"{mf:.5f}", nf])
    log(f"Çıkış profili ({tdir.name}): T3={T3:.1f} K, T4={T4:.1f} K, Tmax={Tmax:.1f} K, OTDF={out['OTDF']:.4f}, "
        f"RTDF={out['RTDF']:.4f}, r*={out['r_peak']:.2f}")
    return {k: (round(v, 6) if isinstance(v, float) else v) for k, v in out.items()}
