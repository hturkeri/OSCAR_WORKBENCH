#!/usr/bin/env python3
"""OSCAR Private — k-ε ailesi doğrulama vakaları (standart k-ε, realizable k-ε; standart duvar fonksiyonları ve
enhanced wall treatment). Regresyona GİRMEZ (dakikalar sürer); model ya da duvar işlemi değiştiğinde koşulur.

Kullanım:
    python3 -B tests/dogrulama_ke.py <cozucu> [calisma_dizini] [--vaka kanal,levha,basamak] [--model M1,M2] [--is N]
                                     [--ozet-md DOSYA]

  cozucu          derlenmiş oscar_private
  calisma_dizini  varsayılan $HOME/op_dogrulama_ke (OP/ DIŞINDA)
  --vaka          koşulacak vaka aileleri (varsayılan hepsi)
  --model         varsayılan k-epsilon,realizable-k-epsilon (k-omega-sst de verilebilir: karşılaştırma için)
  --is N          aynı anda koşan çözücü sayısı (varsayılan 4)

Vakalar ve ölçütler (referanslar yayımlanmış deney / korelasyonlardır; eşikler RANS modellerinin bu vakalardaki
bilinen doğruluğuna göre seçilmiştir, "bilgi" satırları GENEL sonucu etkilemez):

  K1 kanal_swf   Tam kanal 12 m x 0.1 m, 600x20, iki duvar, U_b = 10 m/s (Re_m = 68 500), duvar hücresi y* ~ 80,
                 standart duvar fonksiyonları. Cf (x 8-11.5, gelişmiş) Dean (1978) korelasyonuna göre
                 Cf_D = 0.073 Re_m^-0.25:  |Cf/Cf_D - 1| <= 0.10.
  K2 kanal_ewt   Yarım kanal (üst simetri), 300x60 duvara sıklaştırılmış, duvar hücresi y+ ~ 1, enhanced wall
                 treatment. |Cf/Cf_D - 1| <= 0.10.
  K3 kanal_ewt_kaba  K1 ağında enhanced wall treatment: y+'a duyarsızlık |Cf(K3)/Cf(K2) - 1| <= 0.06.
  L1 levha_ewt   Sıfır basınç gradyanlı düz levha, L = 2 m, U = 10 m/s (Re_L = 1.4e6), y+ ~ 1, EWT. Cf (x 1.0-1.8)
                 White (2006) korelasyonu Cf = 0.455 / ln²(0.06 Re_x) ile:  ortalama |Cf/Cf_W - 1| <= 0.10.
  L2 levha_swf   Aynı levha, duvar hücresi y* ~ 30-60, standart duvar fonksiyonları: <= 0.10 (x 1.0-1.8).
  B1 basamak_ewt Geri basamak, Driver & Seegmiller (1985): basamak H = 12.7 mm, giriş kanalı 8H, genişleme oranı
                 1.125, U_ref = 44.2 m/s (Re_H = 37 400), 0° üst duvar. Deney yeniden tutunma x_r/H = 6.26 ± 0.10.
                 EWT, y+ ~ 1.  |x_r/H / 6.26 - 1| <= 0.20 (standart k-ε'nin ayrılma boyunu ~%10-20 kısa verdiği
                 bilinir; realizable ve SST genellikle %5-10 içinde).
  B2 basamak_swf Aynı geometri, duvar fonksiyonu ağı (y* ~ 30-60), standart duvar fonksiyonları: <= 0.20.
  S1 basamak_swf_dusuk_tu  Sağlamlık: B2, giriş türbülans şiddeti %0.01 (neredeyse laminer giriş sınır tabakası).
                 Çözücü ıraksamadan bitmeli (NaN/Inf yok); x_r bilgi amaçlı.

Ağlar: kanal ve levha çözücünün kutu ağı (mesh.type = box, grading); basamak bu betiğin yazdığı 2B yapılandırılmış
polyMesh (ag_uret.py yazıcısı). numpy gerekir.
"""
import json
import math
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.dont_write_bytecode = True
BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
import numpy as np   # noqa: E402

import ag_uret   # noqa: E402
import vturead   # noqa: E402

RHO, MU = 1.225, 1.7894e-5
NU = MU / RHO


# ------------------------------------------------------------------ ağ yardımcıları
def geometrik(a, b, n, d0):
    """[a, b] aralığında n hücre, a ucundaki ilk hücre boyu d0, geometrik büyüme (b - a > n d0 ise büyür)."""
    L = b - a
    if abs(L - n * d0) < 1e-14 * L:
        return np.linspace(a, b, n + 1)

    def toplam(r):
        return d0 * n if abs(r - 1) < 1e-12 else d0 * (r ** n - 1) / (r - 1)
    lo, hi = (1.0, 10.0) if L > n * d0 else (0.01, 1.0)
    for _ in range(200):
        m = 0.5 * (lo + hi)
        if (toplam(m) < L) == (L > n * d0):
            lo = m
        else:
            hi = m
    r = 0.5 * (lo + hi)
    x = a + d0 * np.concatenate([[0.0], np.cumsum(r ** np.arange(n))])
    x[-1] = b
    return x


def iki_uclu(a, b, n, d0, d1):
    """İki uçta sıklaştırılmış: [a, orta] a'dan d0 ile, [orta, b] b'den d1 ile geometrik."""
    na = n // 2
    m = 0.5 * (a + b)
    sol = geometrik(a, m, na, d0)
    sag = b - geometrik(0.0, b - m, n - na, d1)[::-1]
    return np.concatenate([sol, sag[1:]])


def kutu_grading(L, n, d0):
    """Kutu ağının grading oranı (son/ilk hücre) ilk hücre boyu d0 için."""
    x = geometrik(0.0, L, n, d0)
    return (x[-1] - x[-2]) / (x[1] - x[0])


def basamak_ag(H, X, Y, dz):
    """2B geri basamak polyMesh'i: X, Y düğüm koordinatları (Y'de y = H düğümü bulunmalı), tek z katmanı.
    Etkin hücre: x_c > 0 ya da y_c > H. Yamalar: inlet, outlet, lowerWall (basamak üstü taban, basamak yüzü, alt taban),
    upperWall, frontBack (empty)."""
    nx, ny = len(X) - 1, len(Y) - 1
    xc, yc = 0.5 * (X[1:] + X[:-1]), 0.5 * (Y[1:] + Y[:-1])
    etkin = (xc[None, :] > 0) | (yc[:, None] > H)          # [j, i]
    cid = -np.ones((ny, nx), np.int64)
    cid[etkin] = np.arange(int(etkin.sum()))
    nC = int(etkin.sum())
    NX = nx + 1

    def pid(i, j, k):
        return i + NX * (j + (ny + 1) * k)
    Jg, Ig = np.meshgrid(np.arange(ny + 1), np.arange(nx + 1), indexing="ij")
    pts = []
    for k, z in enumerate((0.0, dz)):
        pts.append(np.stack([X[Ig.ravel()], Y[Jg.ravel()], np.full(Ig.size, z)], axis=1))
    pts = np.concatenate(pts)
    J, I = np.nonzero(etkin)
    C = np.zeros((nC, 3))
    C[cid[J, I]] = np.stack([xc[I], yc[J], np.full(len(I), 0.5 * dz)], axis=1)
    ic, sinir = [], []
    # x yönü yüzleri (i düzlemi)
    for i in range(nx + 1):
        for j in range(ny):
            a = cid[j, i - 1] if i > 0 else -1
            b = cid[j, i] if i < nx else -1
            if a < 0 and b < 0:
                continue
            q = [pid(i, j, 0), pid(i, j + 1, 0), pid(i, j + 1, 1), pid(i, j, 1)]
            if a >= 0 and b >= 0:
                ic.append((q, a, b))
            else:
                h = a if a >= 0 else b
                yama = 0 if i == 0 else (1 if i == nx else 2)       # iç sınır = basamak yüzü
                sinir.append((q, h, yama))
    # y yönü yüzleri (j düzlemi)
    for j in range(ny + 1):
        for i in range(nx):
            a = cid[j - 1, i] if j > 0 else -1
            b = cid[j, i] if j < ny else -1
            if a < 0 and b < 0:
                continue
            q = [pid(i, j, 0), pid(i, j, 1), pid(i + 1, j, 1), pid(i + 1, j, 0)]
            if a >= 0 and b >= 0:
                ic.append((q, a, b))
            else:
                h = a if a >= 0 else b
                yama = 3 if j == ny else 2
                sinir.append((q, h, yama))
    # z yüzleri (frontBack)
    for j, i in zip(J, I):
        c = cid[j, i]
        for k in (0, 1):
            sinir.append(([pid(i, j, k), pid(i + 1, j, k), pid(i + 1, j + 1, k), pid(i, j + 1, k)], c, 4))
    ic_l = [(np.array([t[0] for t in ic], np.int64), np.array([t[1] for t in ic], np.int64),
             np.array([t[2] for t in ic], np.int64))]
    si_l = [(np.array([t[0] for t in sinir], np.int64), np.array([t[1] for t in sinir], np.int64),
             np.array([t[2] for t in sinir], np.int64))]
    eski = ag_uret.YAMALAR
    ag_uret.YAMALAR = [("inlet", "patch"), ("outlet", "patch"), ("lowerWall", "wall"), ("upperWall", "wall"),
                       ("frontBack", "empty")]
    try:
        return ag_uret._kur(pts, ic_l, si_l, C, 5, nC, "basamak %d hücre" % nC)
    finally:
        ag_uret.YAMALAR = eski


# ------------------------------------------------------------------ vaka tanımları
def temel(model, wt, cikti, iters=4000):
    c = {"schema": "oscar-private-case/1",
         "physics": {"flow": True, "energy": False, "turbulence": model},
         "turbulence": {"intensity": 0.05, "length_scale": 0.007},
         "fluid": {"rho": RHO, "mu": MU},
         "numerics": {"convection": "linearUpwind", "relax": {"U": 0.7, "p": 0.3, "turbulence": 0.8}},
         "control": {"iterations": iters, "tolerance": {"U": 1e-6, "p": 1e-5, "turbulence": 1e-6},
                     "log_interval": 200},
         "output": {"dir": cikti}}
    if wt:
        c["turbulence"]["wall_treatment"] = wt
    return c


def kanal(model, wt, kip, cikti):
    c = temel(model, wt, cikti)
    if kip == "kaba":    # K1/K3: tam kanal, iki duvar
        c["mesh"] = {"type": "box", "n": [600, 20, 1], "min": [0, 0, 0], "max": [12.0, 0.1, 0.01],
                     "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "walls",
                               "zmin": "frontBack", "zmax": "frontBack"},
                     "types": {"walls": "wall", "frontBack": "empty"}}
    else:                # K2: yarım kanal, y+ ~ 1
        c["mesh"] = {"type": "box", "n": [300, 60, 1], "min": [0, 0, 0], "max": [12.0, 0.05, 0.01],
                     "grading": [1, kutu_grading(0.05, 60, 6e-5), 1],
                     "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "sym",
                               "zmin": "frontBack", "zmax": "frontBack"},
                     "types": {"walls": "wall", "sym": "symmetry", "frontBack": "empty"}}
        c["boundaries"] = {"sym": {"type": "symmetry"}}
    c.setdefault("boundaries", {}).update({"inlet": {"type": "velocity-inlet", "velocity_magnitude": 10.0},
                                           "outlet": {"type": "pressure-outlet", "pressure": 0},
                                           "walls": {"type": "wall"}})
    c["initial"] = {"velocity": [10, 0, 0]}
    return c


def levha(model, wt, kip, cikti):
    c = temel(model, wt, cikti, 5000)
    d0, ny = (7e-5, 60) if kip == "ince" else (2.4e-3, 30)
    c["mesh"] = {"type": "box", "n": [200, ny, 1], "min": [0, 0, 0], "max": [2.0, 0.3, 0.01],
                 "grading": [1, kutu_grading(0.3, ny, d0), 1],
                 "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "plate", "ymax": "top",
                           "zmin": "frontBack", "zmax": "frontBack"},
                 "types": {"plate": "wall", "frontBack": "empty"}}
    c["turbulence"] = dict(c["turbulence"], intensity=0.01)
    c["boundaries"] = {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 10.0, "turb_intensity": 1.0,
                                 "viscosity_ratio": 10},
                       "outlet": {"type": "pressure-outlet", "pressure": 0},
                       "top": {"type": "pressure-outlet", "pressure": 0},
                       "plate": {"type": "wall"}}
    c["initial"] = {"velocity": [10, 0, 0]}
    return c


H_BASAMAK, U_BASAMAK = 0.0127, 44.2


def basamak(model, wt, kip, cikti, vaka_dizini, tu_yuzde=1.0):
    H = H_BASAMAK
    if kip == "ince":   # y+ ~ 1
        dw, nlo, nup, nxu, nxd = 1.2e-5, 50, 90, 60, 160
    else:               # y* ~ 30-60
        dw, nlo, nup, nxu, nxd = 6.5e-4, 14, 36, 40, 100
    Y = np.concatenate([iki_uclu(0.0, H, nlo, dw, max(dw, 0.004 * H))[:-1], iki_uclu(H, 9 * H, nup, dw, dw)])
    X = np.concatenate([-geometrik(0.0, 80 * H, nxu, 0.05 * H)[::-1],
                        geometrik(0.0, 40 * H, nxd, 0.05 * H if kip == "ince" else 0.08 * H)[1:]])
    X[nxu] = 0.0
    ag = basamak_ag(H, X, Y, 0.1 * H)
    pm = os.path.join(vaka_dizini, "polyMesh_" + kip)
    ag_uret.yaz(ag, pm, "ascii")
    c = temel(model, wt, cikti, 8000)
    c["control"]["tolerance"] = {"U": 1e-5, "p": 1e-5, "turbulence": 1e-5}
    c["mesh"] = {"type": "polyMesh", "path": os.path.abspath(pm)}
    c["turbulence"] = dict(c["turbulence"], intensity=0.01, length_scale=0.1 * H)
    c["fluid"] = {"rho": RHO, "mu": 1.8375e-5}
    c["boundaries"] = {"inlet": {"type": "velocity-inlet", "velocity_magnitude": U_BASAMAK, "turb_intensity": tu_yuzde,
                                 "viscosity_ratio": 10},
                       "outlet": {"type": "pressure-outlet", "pressure": 0},
                       "lowerWall": {"type": "wall"}, "upperWall": {"type": "wall"}, "frontBack": {"type": "empty"}}
    c["initial"] = {"velocity": [U_BASAMAK, 0, 0]}
    return c


# ------------------------------------------------------------------ ölçümler
def oku(d, out):
    sm = json.load(open(os.path.join(d, out, "summary.json")))
    b = vturead.read(os.path.join(d, out, "boundary.vtp"))
    return sm, b, vturead.cell_centres(b)


def cf_kanal(d, out):
    sm, b, bc = oku(d, out)
    adlar = [p["name"] for p in sm["patches"]]
    m = (b["cell"]["patchId"] == adlar.index("walls")) & (bc[:, 0] >= 8.0) & (bc[:, 0] <= 11.5)
    tw = float(np.mean(np.abs(b["cell"]["wallShearStress"][m, 0])))
    return tw / (0.5 * RHO * 10.0 ** 2), float(np.min(b["cell"]["yPlus"][m])), float(np.max(b["cell"]["yPlus"][m]))


def cf_levha(d, out):
    sm, b, bc = oku(d, out)
    adlar = [p["name"] for p in sm["patches"]]
    m = (b["cell"]["patchId"] == adlar.index("plate")) & (bc[:, 0] >= 1.0) & (bc[:, 0] <= 1.8)
    x = bc[m, 0]
    cf = np.abs(b["cell"]["wallShearStress"][m, 0]) / (0.5 * RHO * 10.0 ** 2)
    rex = 10.0 * x / NU
    cfw = 0.455 / np.log(0.06 * rex) ** 2
    yp = b["cell"]["yPlus"][m]
    return float(np.mean(np.abs(cf / cfw - 1))), float(np.mean(cf / cfw - 1)), float(np.min(yp)), float(np.max(yp))


def yeniden_tutunma(d, out):
    """Alt taban (y = 0, x > 0) kayma gerilmesinin geri akıştan (τ_x < 0) ileri akışa geçtiği son nokta / H."""
    sm, b, bc = oku(d, out)
    adlar = [p["name"] for p in sm["patches"]]
    m = (b["cell"]["patchId"] == adlar.index("lowerWall")) & (np.abs(bc[:, 1]) < 1e-9) & (bc[:, 0] > 0)
    x = bc[m, 0]
    o = np.argsort(x)
    x, t = x[o], b["cell"]["wallShearStress"][m, 0][o]
    if t[-1] < 0:
        t = -t   # işaret sözleşmesi: tutunmuş akış (çıkış yakını) pozitif
    gec = np.nonzero((t[:-1] < 0) & (t[1:] >= 0))[0]
    if len(gec) == 0:
        return float("nan")
    i = gec[-1]
    xr = x[i] - t[i] * (x[i + 1] - x[i]) / (t[i + 1] - t[i])
    return float(xr / H_BASAMAK)


# ------------------------------------------------------------------ sürücü
def kos(cozucu, d, ad, vaka):
    os.makedirs(d, exist_ok=True)
    js = os.path.join(d, ad + ".json")
    json.dump(vaka, open(js, "w"), indent=1)
    with open(os.path.join(d, ad + ".log"), "w") as f:
        r = subprocess.run([cozucu, ad + ".json"], cwd=d, stdout=f, stderr=subprocess.STDOUT)
    son = open(os.path.join(d, ad + ".log"), encoding="utf-8", errors="replace").read().strip().splitlines()
    return r.returncode, (son[-1] if son else "")


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    cozucu = os.path.abspath(argv[1])
    cal = os.path.expanduser("~/op_dogrulama_ke")
    vakalar, modeller, isci, ozet_md = ["kanal", "levha", "basamak"], ["k-epsilon", "realizable-k-epsilon"], 4, None
    i = 2
    while i < len(argv):
        a = argv[i]
        if a == "--vaka":
            vakalar = argv[i + 1].split(","); i += 2
        elif a == "--model":
            modeller = argv[i + 1].split(","); i += 2
        elif a == "--is":
            isci = int(argv[i + 1]); i += 2
        elif a == "--ozet-md":
            ozet_md = argv[i + 1]; i += 2
        else:
            cal = os.path.abspath(a); i += 1
    os.makedirs(cal, exist_ok=True)
    isler = []   # (aile, kip, wt, model, ad)
    for m in modeller:
        sst = m == "k-omega-sst"
        if "kanal" in vakalar:
            isler += [("kanal", "kaba", None if sst else "standard-wall-functions", m, "kanal_swf"),
                      ("kanal", "ince", None if sst else "enhanced-wall-treatment", m, "kanal_ewt")]
            if not sst:
                isler.append(("kanal", "kaba", "enhanced-wall-treatment", m, "kanal_ewt_kaba"))
        if "levha" in vakalar:
            isler += [("levha", "ince", None if sst else "enhanced-wall-treatment", m, "levha_ewt"),
                      ("levha", "kaba", None if sst else "standard-wall-functions", m, "levha_swf")]
        if "basamak" in vakalar:
            isler += [("basamak", "ince", None if sst else "enhanced-wall-treatment", m, "basamak_ewt"),
                      ("basamak", "kaba", None if sst else "standard-wall-functions", m, "basamak_swf"),
                      ("basamak", "kaba", None if sst else "standard-wall-functions", m, "basamak_swf_dusuk_tu")]
    # basamak ağlarını önceden (paralel koşulardan önce) yaz
    sonuc = {}

    def is_(t):
        aile, kip, wt, m, ad = t
        d = os.path.join(cal, m, ad)
        out = "out_" + ad
        if aile == "kanal":
            v = kanal(m, wt, kip, out)
        elif aile == "levha":
            v = levha(m, wt, kip, out)
        else:
            v = basamak(m, wt, kip, out, d, 0.01 if ad.endswith("dusuk_tu") else 1.0)
        rc, son = kos(cozucu, d, ad, v)
        return t, d, out, rc, son

    with ThreadPoolExecutor(max_workers=isci) as ex:
        for t, d, out, rc, son in ex.map(is_, isler):
            sonuc[(t[3], t[4])] = (d, out, rc, son)
            print("koştu  %-22s %-15s %s" % (t[3], t[4], son), flush=True)

    satirlar, hata = [], 0

    def ekle(ad, deger, esik, kip="<="):
        nonlocal hata
        if esik is None:
            durum = "bilgi"
        elif deger != deger:
            durum = "KALDI"
        elif kip == "<=":
            durum = "GEÇTİ" if deger <= esik else "KALDI"
        else:
            durum = "GEÇTİ" if esik[0] <= deger <= esik[1] else "KALDI"
        hata += durum == "KALDI"
        satirlar.append((ad, deger, esik, durum))

    cfD = 0.073 * (10.0 * 0.1 / NU) ** -0.25
    for m in modeller:
        def al(ad):
            r = sonuc.get((m, ad))
            if r is None:
                return None
            if r[2] != 0:
                ekle("%s %s: çözücü hata verdi (%s)" % (m, ad, r[3]), float("nan"), 0)
                return None
            return r
        cf2 = None
        for ad, et in (("kanal_swf", "K1"), ("kanal_ewt", "K2"), ("kanal_ewt_kaba", "K3")):
            r = al(ad)
            if not r:
                continue
            cf, y0, y1 = cf_kanal(r[0], r[1])
            if ad == "kanal_ewt":
                cf2 = cf
            ekle("%s %s %s Cf=%.4e Dean %.4e, y+ %.2f-%.2f; |Cf/Cf_D-1|" % (et, m, ad, cf, cfD, y0, y1),
                 abs(cf / cfD - 1), 0.10)
            if ad == "kanal_ewt_kaba" and cf2:
                ekle("K3 %s y+ duyarsızlığı |Cf(kaba EWT)/Cf(ince EWT)-1|" % m, abs(cf / cf2 - 1), 0.06)
        for ad, et in (("levha_ewt", "L1"), ("levha_swf", "L2")):
            r = al(ad)
            if not r:
                continue
            e, eo, y0, y1 = cf_levha(r[0], r[1])
            ekle("%s %s %s Cf/Cf_White-1 ort. %+.3f, y+ %.2f-%.2f; ort.|Cf/Cf_W-1|" % (et, m, ad, eo, y0, y1), e, 0.10)
        for ad, et in (("basamak_ewt", "B1"), ("basamak_swf", "B2")):
            r = al(ad)
            if not r:
                continue
            xr = yeniden_tutunma(r[0], r[1])
            ekle("%s %s %s x_r/H = %.2f (deney 6.26); |x_r/6.26-1|" % (et, m, ad, xr), abs(xr / 6.26 - 1), 0.20)
        r = al("basamak_swf_dusuk_tu")
        if r:
            ekle("S1 %s basamak_swf_dusuk_tu (giriş Tu %%0.01) ıraksamadı; x_r/H (bilgi)" % m,
                 yeniden_tutunma(r[0], r[1]), None)
    print()
    print("%-100s %10s %8s  %s" % ("ölçüt", "değer", "eşik", "durum"))
    for ad, v, e, d in satirlar:
        print("%-100s %10.4g %8s  %s" % (ad, v, "-" if e is None else e, d))
    genel = "GEÇTİ" if hata == 0 else "KALDI"
    print("\nGENEL (k-ε doğrulama): %s" % genel)
    if ozet_md:
        with open(ozet_md, "a", encoding="utf-8") as f:
            f.write("| ölçüt | değer | eşik | durum |\n|---|---|---|---|\n")
            for ad, v, e, d in satirlar:
                f.write("| %s | %.4g | %s | %s |\n" % (ad, v, "-" if e is None else e, d))
            f.write("\n**GENEL (k-ε doğrulama): %s**\n" % genel)
    return 0 if hata == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
