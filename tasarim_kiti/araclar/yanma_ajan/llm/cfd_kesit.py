"""cfd_kesit.py: OpenFOAM yanma odası vakasından geometriden bağımsız kesit resimleri ve sayıları.

    <ANSYS .venv python> llm/cfd_kesit.py --vaka <case klasörü> [--zaman son] [--ortalama]
                         [--alanlar T,Ux,p,Zmean] [--n 8] [--aci 3] [--cikti klasör]
    ya da --kayit "Tur 13 ortalama" (aerojet/hesap/turlar.json kaydı)

Üretilenler (cikti klasörüne):
  <alan>_eksenel.png   çıkıştan (outlet) girişe (inlet) doğru n eksenel kesit (x = sabit düzlemler)
  <alan>_periyodik.png iki periyodik yüzeydeki değerler ve farkları (periyodiklik denetimi)
  <alan>_meridyen.png  periyodik yüzeyler arasındaki açılarda meridyen (x-r) kesitleri
  kesitler.json        her kesitin sayıları (model resmi göremez; yorum bu sayılarla yapılır)

Geometriden bağımsızlık: motor ekseni ve merkezi boundary dosyasındaki cyclic yamaların rotationAxis /
rotationCentre değerinden, yoksa giriş-çıkış yama merkezlerinden bulunur; kesit konumları giriş ve çıkış
yamalarının eksen üzerindeki yerinden, kesit kalınlığı yerel hücre boyutundan hesaplanır. Sabit koordinat yoktur.
Dosyaları yalnız okur.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import numpy as np

_KIT_WB = Path(__file__).resolve().parents[2] / "ANSYS_WORKBENCH"  # kitle gelen ayna (betikler ve belgeler)
KOK = Path(os.environ.get("ANSYS_WORKBENCH") or _KIT_WB)
sys.path.insert(0, str(KOK / "aerojet" / "hesap"))
from aero_oku import Vaka  # noqa: E402  (yalnız ağ ve alan okuyucusu kullanılır)


# ---------------------------------------------------------------- okuma
def yamalar(case: Path):
    s = re.sub(r"//.*", "", (case / "constant/polyMesh/boundary").read_text("latin1"))
    out = {}
    for ad, g in re.findall(r"(\w+)\s*\{([^{}]*)\}", s):
        if "nFaces" not in g:
            continue
        d = {"n": int(re.search(r"nFaces\s+(\d+)", g)[1]), "bas": int(re.search(r"startFace\s+(\d+)", g)[1]),
             "tip": re.search(r"type\s+(\w+)", g)[1]}
        for k in ("rotationAxis", "rotationCentre"):
            m = re.search(k + r"\s*\(([^)]*)\)", g)
            if m:
                d[k] = np.array(m[1].split(), float)
        m = re.search(r"neighbourPatch\s+(\w+)", g)
        if m:
            d["komsu"] = m[1]
        out[ad] = d
    return out


def son_zaman(case: Path):
    yer = case / "processor0" if (case / "processor0").is_dir() else case
    z = [p.name for p in yer.iterdir() if p.is_dir() and re.fullmatch(r"[0-9.eE+-]+", p.name) and float(p.name) > 0]
    if not z:
        raise SystemExit(f"{yer} içinde zaman klasörü yok")
    return max(z, key=float)


def vaka_ac(case: Path, zaman: str, ortalama: bool):
    v = Vaka.__new__(Vaka)
    v.bilgi, v.kok, v.C, v.t, v.ek, v._alan = {}, case, case, zaman, ("Mean" if ortalama else ""), {}
    v._ag()
    return v


def alan(v, ad, ex):
    if ad in ("Ux", "Umag"):
        U = v.al("U", 3)
        if U is None:
            return None
        return U @ ex if ad == "Ux" else np.linalg.norm(U, axis=1)
    return v.al(ad)


# ---------------------------------------------------------------- geometri
def eksen(v, Y, eksen_arg=None):
    cyc = [d for d in Y.values() if d["tip"] == "cyclic" and "rotationAxis" in d]
    if eksen_arg is not None:
        ex, c0 = np.array(eksen_arg[:3], float), np.array(eksen_arg[3:], float) * 1e3
        kaynak = "kullanıcı"
    elif cyc:
        ex, c0 = cyc[0]["rotationAxis"], cyc[0].get("rotationCentre", np.zeros(3)) * 1e3
        kaynak = "boundary rotationAxis"
    else:
        gi, ci = v.fc[sl(Y["inlet"])].mean(0), v.fc[sl(Y["outlet"])].mean(0)
        ex, c0 = ci - gi, np.zeros(3)
        kaynak = "giriş-çıkış doğrultusu (cyclic yok)"
    ex = ex / np.linalg.norm(ex)
    m = v.cc.mean(0) - c0
    e1 = m - (m @ ex) * ex
    if np.linalg.norm(e1) < 1e-9:
        e1 = np.cross(ex, [0, 0, 1]) if abs(ex[2]) < .9 else np.cross(ex, [0, 1, 0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(ex, e1)
    return ex, c0, e1, e2, kaynak


def sl(d):
    return slice(d["bas"], d["bas"] + d["n"])


def silindirik(p, ex, c0, e1, e2):
    q = p - c0
    xa = q @ ex
    a, b = q @ e1, q @ e2
    return xa, np.hypot(a, b), np.degrees(np.arctan2(b, a)), a, b


def kesen_hucreler(v, n, d0, yari=None):
    """n·(p − c) = d0 düzlemini gerçekten kesen hücreler (nokta aralığı düzlemi içeriyor); boşluksuz kesit verir.
    yari = (c0, e) verilirse yalnız e yönündeki yarım düzlem (meridyen kesiti için)."""
    sp = v.P @ n
    sv = sp[v.yuz_nokta]
    fmin = np.minimum.reduceat(sv, v.yuz_bas[:-1])
    fmax = np.maximum.reduceat(sv, v.yuz_bas[:-1])
    cmin = np.full(v.nc, np.inf)
    cmax = np.full(v.nc, -np.inf)
    np.minimum.at(cmin, v.own, fmin)
    np.minimum.at(cmin, v.nei, fmin[:v.ni])
    np.maximum.at(cmax, v.own, fmax)
    np.maximum.at(cmax, v.nei, fmax[:v.ni])
    s = (cmin <= d0) & (cmax >= d0)
    if yari is not None:
        s &= (v.cc - yari[0]) @ yari[1] > 0
    return s


# ---------------------------------------------------------------- çizim
def ciz_panel(ax, u, w, f, h, vmin, vmax, cmap, sifir=False):
    import matplotlib.tri as mtri
    if len(u) < 4:
        ax.text(0.5, 0.5, "hücre yok", transform=ax.transAxes, ha="center")
        return None
    t = mtri.Triangulation(u, w)
    tri = t.triangles
    kenar = np.max([np.hypot(u[tri[:, i]] - u[tri[:, (i + 1) % 3]], w[tri[:, i]] - w[tri[:, (i + 1) % 3]])
                    for i in range(3)], axis=0)
    hy = np.max(h[tri], axis=1)
    t.set_mask(kenar > 2.2 * hy)
    im = ax.tripcolor(t, f, shading="gouraud", cmap=cmap, vmin=vmin, vmax=vmax)
    if sifir and np.nanmin(f) < 0 < np.nanmax(f):
        try:
            ax.tricontour(t, f, levels=[0], colors="w", linewidths=0.8)
        except Exception:  # noqa: BLE001
            pass
    ax.set_aspect("equal")
    return im


def istatistik(f, w):
    w = np.maximum(w, 0)
    if not len(f) or w.sum() <= 0:
        return None
    o = float(np.average(f, weights=w))
    return {"ort": round(o, 4), "min": round(float(f.min()), 4), "maks": round(float(f.max()), 4),
            "std": round(float(np.sqrt(np.average((f - o) ** 2, weights=w))), 4), "hucre": int(len(f))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vaka")
    ap.add_argument("--kayit")
    ap.add_argument("--zaman", default="son")
    ap.add_argument("--ortalama", action="store_true")
    ap.add_argument("--alanlar", default="T,Ux,p,Zmean")
    ap.add_argument("--n", type=int, default=8, help="eksenel kesit sayısı (çıkıştan girişe)")
    ap.add_argument("--aci", type=int, default=3, help="periyodik yüzeyler arası meridyen kesit sayısı")
    ap.add_argument("--eksen", type=float, nargs=6, default=None, help="ex ey ez cx cy cz (merkez m)")
    ap.add_argument("--cikti", default=None)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if a.kayit:
        tj = json.loads((KOK / "aerojet/hesap/turlar.json").read_text("utf-8"))[a.kayit]
        case, zaman, ort = KOK / tj["vaka"], str(tj["zaman"]), bool(tj.get("ortalama"))
        ad = a.kayit.replace(" ", "_")
    else:
        case, ort = Path(a.vaka), a.ortalama
        zaman = son_zaman(case) if a.zaman == "son" else a.zaman
        ad = case.parent.parent.name if case.name == "case" else case.name
    cikti = Path(a.cikti or Path(__file__).resolve().parent / "cikti" / "kesitler" / ad)
    cikti.mkdir(parents=True, exist_ok=True)
    Y = yamalar(case)
    v = vaka_ac(case, zaman, ort)
    ex, c0, e1, e2, ek_kaynak = eksen(v, Y, a.eksen)
    xa, r, th, ua, ub = silindirik(v.cc, ex, c0, e1, e2)
    h = np.cbrt(np.abs(v.V))
    fxa = (v.fc - c0) @ ex
    x_in = float(np.average(fxa[sl(Y["inlet"])], weights=np.linalg.norm(v.Sf[sl(Y["inlet"])], axis=1)))
    x_out = float(np.average(fxa[sl(Y["outlet"])], weights=np.linalg.norm(v.Sf[sl(Y["outlet"])], axis=1)))
    xs = x_out + (x_in - x_out) * np.linspace(0.03, 0.97, a.n)
    cyc = [(k, d) for k, d in Y.items() if d["tip"] == "cyclic"]
    rapor = {"vaka": str(case), "zaman": zaman, "ortalama": ort, "hucre": int(v.nc),
             "eksen": {"yon": ex.round(6).tolist(), "merkez_mm": c0.round(4).tolist(), "kaynak": ek_kaynak},
             "x_giris_mm": round(x_in, 3), "x_cikis_mm": round(x_out, 3), "eksenel_kesit_x_mm": xs.round(2).tolist(),
             "sektor_acisi_derece": round(float(th.max() - th.min()), 2), "alanlar": {}, "resimler": []}
    KES_X = [kesen_hucreler(v, ex, x0 + c0 @ ex) for x0 in xs]
    KES_T = []
    cyc_aci = None
    if cyc:
        d1 = cyc[0][1]
        d2 = Y[d1.get("komsu", cyc[1][0] if len(cyc) > 1 else cyc[0][0])]
        aci = lambda q: float(np.degrees(np.arctan2(q @ e2, q @ e1)))  # noqa: E731
        t1, t2 = aci(v.fc[sl(d1)].mean(0) - c0), aci(v.fc[sl(d2)].mean(0) - c0)
        cyc_aci = (t1, t2, np.linspace(t1, t2, a.aci + 2)[1:-1])
        for t0 in cyc_aci[2]:
            tr = np.radians(t0)
            yon = np.cos(tr) * e1 + np.sin(tr) * e2
            nrm = -np.sin(tr) * e1 + np.cos(tr) * e2
            KES_T.append(kesen_hucreler(v, nrm, c0 @ nrm, (c0, yon)))
        rapor["periyodik_acilar_derece"] = [round(t1, 2), round(t2, 2)]
    CMAP = {"T": "inferno", "Ux": "RdBu_r", "p": "viridis", "Zmean": "plasma"}
    for an in [s.strip() for s in a.alanlar.split(",") if s.strip()]:
        f = alan(v, an, ex)
        if f is None:
            rapor["alanlar"][an] = {"hata": "alan bu kayıtta yok"}
            continue
        lo, hi = np.percentile(f, [0.5, 99.5])
        if an == "Ux":
            m = max(abs(lo), abs(hi))
            lo, hi = -m, m
        cm = CMAP.get(an, "viridis")
        R = {"eksenel": [], "periyodik": None, "meridyen": []}
        # --- eksenel kesitler: çıkıştan girişe
        nc = min(4, a.n)
        nr = int(np.ceil(a.n / nc))
        fig, axs = plt.subplots(nr, nc, figsize=(4 * nc, 3.6 * nr), squeeze=False)
        im = None
        for i, x0 in enumerate(xs):
            s = KES_X[i]
            ax = axs[i // nc][i % nc]
            im = ciz_panel(ax, ub[s], ua[s], f[s], h[s], lo, hi, cm, an == "Ux") or im
            ax.set_title(f"x = {x0:.1f} mm", fontsize=9)
            st = istatistik(f[s], v.V[s] / h[s])
            if st:
                st["x_mm"] = round(float(x0), 2)
                if an == "Ux":
                    st["geri_akis_alan_%"] = round(100 * float(((f[s] < 0) * v.V[s] / h[s]).sum() /
                                                              (v.V[s] / h[s]).sum()), 2)
                R["eksenel"].append(st)
        for j in range(a.n, nr * nc):
            axs[j // nc][j % nc].axis("off")
        if im is not None:
            fig.colorbar(im, ax=axs, shrink=0.8, label=an)
        fig.suptitle(f"{ad}: {an}, eksenel kesitler (çıkıştan girişe)")
        p = cikti / f"{an}_eksenel.png"
        fig.savefig(p, dpi=110)
        plt.close(fig)
        rapor["resimler"].append(str(p))
        # --- periyodik yüzeyler
        if cyc:
            k1, d1 = cyc[0]
            d2 = Y[d1.get("komsu", cyc[1][0] if len(cyc) > 1 else k1)]
            o1, o2 = v.own[sl(d1)], v.own[sl(d2)]
            f1, f2 = f[o1], f[o2]
            fx1, fr1 = silindirik(v.fc[sl(d1)], ex, c0, e1, e2)[:2]
            fx2, fr2 = silindirik(v.fc[sl(d2)], ex, c0, e1, e2)[:2]
            hf = np.sqrt(np.linalg.norm(v.Sf[sl(d1)], axis=1))
            fark = f2 - f1 if len(f1) == len(f2) else None
            fig, axs = plt.subplots(1, 3 if fark is not None else 2, figsize=(15, 4), squeeze=False)
            ciz_panel(axs[0][0], fx1, fr1, f1, hf, lo, hi, cm, an == "Ux")
            axs[0][0].set_title(k1)
            im = ciz_panel(axs[0][1], fx2, fr2, f2, hf, lo, hi, cm, an == "Ux")
            axs[0][1].set_title(d1.get("komsu", "periyodik 2"))
            if im is not None:
                fig.colorbar(im, ax=axs[0][:2].tolist(), shrink=0.8, label=an)
            per = {"yuz_sayisi": int(len(f1)), k1: istatistik(f1, hf ** 2),
                   d1.get("komsu", "p2"): istatistik(f2, hf ** 2)}
            if fark is not None:
                fm = float(np.percentile(np.abs(fark), 99)) or 1.0
                im2 = ciz_panel(axs[0][2], fx1, fr1, fark, hf, -fm, fm, "RdBu_r")
                axs[0][2].set_title("fark (2 − 1)")
                if im2 is not None:
                    fig.colorbar(im2, ax=axs[0][2], shrink=0.8)
                aralik = float(hi - lo) or 1.0
                per["fark"] = {"ort_mutlak": round(float(np.average(np.abs(fark), weights=hf ** 2)), 4),
                               "p99_mutlak": round(fm, 4), "maks_mutlak": round(float(np.abs(fark).max()), 4),
                               "p99_aralik_orani_%": round(100 * fm / aralik, 2)}
            for axx in axs[0]:
                axx.set_xlabel("x [mm]")
                axx.set_ylabel("r [mm]")
            fig.suptitle(f"{ad}: {an}, periyodik yüzeyler")
            p = cikti / f"{an}_periyodik.png"
            fig.savefig(p, dpi=110)
            plt.close(fig)
            rapor["resimler"].append(str(p))
            R["periyodik"] = per
            # --- meridyen kesitleri: periyodik yüzeyler arasındaki açılar
            t1, t2, acilar = cyc_aci
            fig, axs = plt.subplots(a.aci, 1, figsize=(10, 3 * a.aci), squeeze=False)
            for i, t0 in enumerate(acilar):
                s = KES_T[i]
                im = ciz_panel(axs[i][0], xa[s], r[s], f[s], h[s], lo, hi, cm, an == "Ux") or im
                axs[i][0].set_title(f"θ = {t0:.1f}° (periyodik yüzeyler {t1:.1f}° / {t2:.1f}°)", fontsize=9)
                st = istatistik(f[s], v.V[s] / h[s])
                if st:
                    st["aci_derece"] = round(t0, 2)
                    R["meridyen"].append(st)
            if im is not None:
                fig.colorbar(im, ax=axs, shrink=0.8, label=an)
            p = cikti / f"{an}_meridyen.png"
            fig.savefig(p, dpi=110)
            plt.close(fig)
            rapor["resimler"].append(str(p))
        rapor["alanlar"][an] = R
    # çıkış yaması (kesin yüz değerleri: debi ağırlıklı)
    if v.al("T") is not None:
        T = v.al("T")
        so, si = sl(Y["outlet"]), sl(Y["inlet"])
        try:
            v._debi()
            mo, mi = np.maximum(v.phi[so], 0), np.maximum(-v.phi[si], 0)
        except Exception:  # noqa: BLE001  debi okunamazsa yüz alanıyla ağırlıkla
            mo, mi = np.linalg.norm(v.Sf[so], axis=1), np.linalg.norm(v.Sf[si], axis=1)
        To, Ti = T[v.own[so]], T[v.own[si]]
        T4 = float(np.average(To, weights=mo)) if mo.sum() > 0 else float(To.mean())
        T3 = float(np.average(Ti, weights=mi)) if mi.sum() > 0 else float(Ti.mean())
        rapor["cikis"] = {"T4_debi_ort_K": round(T4, 1), "T3_giris_K": round(T3, 1), "T_maks_K": round(float(To.max()), 1),
                          "OTDF_yuz": round((float(To.max()) - T4) / (T4 - T3), 4) if T4 - T3 > 50 else None}
        if T4 - T3 <= 50:
            rapor["cikis"]["not"] = "yanmasız (soğuk) koşu: OTDF anlamsız"
    (cikti / "kesitler.json").write_text(json.dumps(rapor, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps({k: rapor[k] for k in ("vaka", "zaman", "hucre", "eksen", "sektor_acisi_derece", "resimler")},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
