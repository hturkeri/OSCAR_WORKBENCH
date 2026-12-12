#!/usr/bin/env python3
"""hiz_karsilastir.py koşularını özetler: hız tablosu + OSCAR/OpenFOAM sonuç farkı (Markdown ve JSON).

Kullanım:
    python3 -B tools/hiz_karsilastirma/karsilastir.py <calisma_dizini> [--md rapor.md] [--json rapor.json]

Her <calisma_dizini>/<vaka>/<cozucu>_np<N>_<kip>[_etiket]/sonuc.json okunur. Sonuç farkı, aynı vaka ve aynı np'deki
"yakinsama" koşularının son alanları arasında hücre hücre hesaplanır (iki çözücü aynı polyMesh'i, aynı hücre sırasıyla
okur):
  dU_L2   = ||U_oscar - U_of||_2 / (sqrt(N) U_ref)        (hacim ağırlıksız, tüm hücreler)
  dU_maks = max |U_oscar - U_of| / U_ref
  dp_L2   = ||p'_oscar - p'_of||_2 / (sqrt(N) 0.5 rho U_ref^2)  (p' = p - ortalama; OpenFOAM p kinematik -> x rho)
Vakaya özgü mühendislik büyüklükleri:
  kavite   orta düşey çizgide (x = z = 0.5) u(y) en büyük farkı / U_kapak ve u_min (birincil girdap gücü)
  basamak  yeniden tutunma boyu x_r/H (alt duvar komşu hücre Ux işaret değişimi; deney 6.26)
  kanal3b  giriş-çıkış basınç düşümü Δp [Pa] (ilk ve son hücre sütunu ortalaması) ve çıkış yakını eksen hızı
"""
import glob
import json
import math
import os
import re
import sys

sys.dont_write_bytecode = True
BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(BURASI)), "tests"))
import numpy as np   # noqa: E402

import vturead       # noqa: E402

H_B = 0.0127


# ---------------------------------------------------------------- okuyucular
def of_alan(d, ad):
    """OpenFOAM son zaman dizinindeki ASCII iç alanı (uniform da olabilir)."""
    zamanlar = [z for z in os.listdir(d) if re.fullmatch(r"[0-9.e+-]+", z) and z != "0"]
    if not zamanlar:
        return None
    z = max(zamanlar, key=float)
    txt = open(os.path.join(d, z, ad)).read()
    i = txt.index("internalField")
    m = re.match(r"internalField\s+nonuniform\s+List<(\w+)>\s*(\d+)\s*\(", txt[i:])
    if not m:
        return None
    n = int(m.group(2))
    govde = txt[i + m.end():]
    if m.group(1) == "vector":
        sayi = np.array(re.findall(r"[-+0-9.eE]+", govde[:govde.index("\n)")].replace("(", " ").replace(")", " ")),
                        float)
        return sayi[:3 * n].reshape(n, 3)
    return np.array(govde[:govde.index("\n)")].split(), float)[:n]


def merkezler(v):
    pts, conn, off = v["points"], v["connectivity"], v["offsets"]
    if len(off) and np.all(np.diff(np.concatenate([[0], off])) == 8):
        return pts[conn.reshape(-1, 8)].mean(axis=1)
    return vturead.cell_centres(v)


# ---------------------------------------------------------------- ölçütler
def muhendislik(vaka, C, U, p, rho):
    o = {}
    if vaka.startswith("kavite"):
        n = round(len(C) ** (1 / 3))
        h = 1.0 / n
        m = (np.abs(C[:, 0] - 0.5) <= 0.5 * h + 1e-12) & (np.abs(C[:, 2] - 0.5) <= 0.5 * h + 1e-12)
        y = C[m, 1]
        u = U[m, 0]
        ys = np.unique(np.round(y, 12))
        prof = np.array([u[np.abs(y - yy) < 1e-9].mean() for yy in ys])
        o["u_min"] = float(prof.min())
        o["_prof"] = prof
    elif vaka.startswith("basamak"):
        alt = (C[:, 0] > 0) & (C[:, 1] < 0.5 * 6.5e-4 + 1e-9)
        x, ux = C[alt, 0], U[alt, 0]
        s = np.argsort(x)
        x, ux = x[s], ux[s]
        g = np.nonzero((ux[:-1] < 0) & (ux[1:] >= 0))[0]
        if len(g):
            i = g[-1]
            o["xr_H"] = float((x[i] - ux[i] * (x[i + 1] - x[i]) / (ux[i + 1] - ux[i])) / H_B)
    elif vaka.startswith("kanal3b"):
        xs = np.unique(np.round(C[:, 0], 10))
        p1 = p[np.abs(C[:, 0] - xs[0]) < 1e-9].mean()
        p2 = p[np.abs(C[:, 0] - xs[-1]) < 1e-9].mean()
        o["dp_Pa"] = float(p1 - p2)
        xe = xs[np.argmin(np.abs(xs - 2.8))]
        mx = np.abs(C[:, 0] - xe) < 1e-9
        r = np.hypot(C[mx, 1] - 0.05, C[mx, 2] - 0.05)
        o["U_eksen"] = float(U[mx, 0][np.argmin(r)])
    return o


def fark(vaka, d_os, d_of):
    v = vturead.read(os.path.join(d_os, "out", "result.vtu"))
    vk = json.load(open(os.path.join(d_os, "vaka.json")))
    rho = vk["fluid"]["rho"]
    Uo, po = v["cell"]["U"], v["cell"]["p"]
    Uf, pf = of_alan(d_of, "U"), of_alan(d_of, "p")
    if Uf is None or pf is None or len(Uf) != len(Uo):
        return None
    pf = pf * rho
    C = merkezler(v)
    if vaka.startswith("kavite"):
        Uref = 1.0
    else:
        Uref = max(abs(x) for b in vk["boundaries"].values() for x in [b.get("velocity_magnitude", 0)])
    N = len(Uo)
    dU = np.linalg.norm(Uo - Uf, axis=1)
    pp = (po - po.mean()) - (pf - pf.mean())
    o = {"dU_L2": float(np.sqrt(np.mean(dU ** 2)) / Uref), "dU_maks": float(dU.max() / Uref),
         "dp_L2": float(np.sqrt(np.mean(pp ** 2)) / (0.5 * rho * Uref ** 2))}
    mo = muhendislik(vaka, C, Uo, po, rho)
    mf = muhendislik(vaka, C, Uf, pf, rho)
    if "_prof" in mo:
        o["u_cizgi_maks_fark"] = float(np.max(np.abs(mo.pop("_prof") - mf.pop("_prof"))) / Uref)
    o["oscar"] = mo
    o["openfoam"] = mf
    return o


# ---------------------------------------------------------------- tablo
def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    kok = os.path.abspath(argv[1])
    md = js = None
    if "--md" in argv:
        md = argv[argv.index("--md") + 1]
    if "--json" in argv:
        js = argv[argv.index("--json") + 1]
    kayit = []
    for f in sorted(glob.glob(os.path.join(kok, "*", "*", "sonuc.json"))):
        s = json.load(open(f))
        s.pop("iter_zaman", None)
        s["koşu"] = os.path.basename(os.path.dirname(f))
        kayit.append(s)
    satir = ["| vaka | kip | np | çözücü | iterasyon | yakınsadı | s/iter | döngü [s] | toplam [s] | tepe bellek [MB] |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    oran = ["| vaka | kip | np | OpenFOAM / OSCAR süre oranı (döngü) | s/iter oranı | toplam oranı | bellek oranı |",
            "|---|---|---|---|---|---|---|"]
    gruplar = {}
    for s in kayit:
        et = s["koşu"].split("_", 3)[3] if s["koşu"].count("_") >= 3 else ""
        gruplar.setdefault((s["vaka"], s["kip"], s["np"], et), {})[s["cozucu"]] = s
        satir.append("| %s | %s | %d | %s | %d | %s | %.4g | %.1f | %.1f | %.0f |" % (
            s["vaka"], s["kip"] + (" " + et if et else ""), s["np"], s["cozucu"], s["iterasyon"],
            "evet" if s["yakinsadi"] else "hayır", s.get("s_per_iter", float("nan")), s.get("dongu_s", float("nan")),
            s["toplam_s"], s["tepe_rss_mb"]))
    farklar = {}
    for (vaka, kip, np_, et), g in sorted(gruplar.items()):
        if "oscar" in g and "openfoam" in g:
            a, b = g["oscar"], g["openfoam"]
            oran.append("| %s | %s | %d | %.2f | %.2f | %.2f | %.2f |" % (
                vaka, kip + (" " + et if et else ""), np_, b.get("dongu_s", math.nan) / a.get("dongu_s", math.nan),
                b.get("s_per_iter", math.nan) / a.get("s_per_iter", math.nan), b["toplam_s"] / a["toplam_s"],
                b["tepe_rss_mb"] / a["tepe_rss_mb"]))
            if kip == "yakinsama":
                f = fark(vaka, a["dizin"], b["dizin"])
                if f:
                    farklar["%s np%d%s" % (vaka, np_, " " + et if et else "")] = f
    # etiketli (ör. simplec) yalnız-OpenFOAM koşuları: aynı vaka/np'deki OSCAR SIMPLE koşusuyla
    ek = ["| vaka | np | koşu | iterasyon | döngü [s] | OSCAR SIMPLE iterasyon | OSCAR döngü [s] | OSCAR / koşu süre oranı |",
          "|---|---|---|---|---|---|---|---|"]
    for (vaka, kip, np_, et), g in sorted(gruplar.items()):
        if et and "openfoam" in g and "oscar" not in g:
            a = gruplar.get((vaka, kip, np_, ""), {}).get("oscar")
            b = g["openfoam"]
            if a:
                ek.append("| %s | %d | openfoam %s | %d | %.1f | %d | %.1f | %.2f |" % (
                    vaka, np_, et, b["iterasyon"], b.get("dongu_s", math.nan), a["iterasyon"],
                    a.get("dongu_s", math.nan), a.get("dongu_s", math.nan) / b.get("dongu_s", math.nan)))
    dsat = ["| vaka | dU_L2 / U_ref | dU_maks / U_ref | dp_L2 / (½ρU²) | büyüklük: OSCAR | büyüklük: OpenFOAM |",
            "|---|---|---|---|---|---|"]
    for k, f in farklar.items():
        bo = ", ".join("%s %.4g" % kv for kv in f["oscar"].items())
        bf = ", ".join("%s %.4g" % kv for kv in f["openfoam"].items())
        if "u_cizgi_maks_fark" in f:
            bo += " (orta çizgi u farkı maks %.3g)" % f["u_cizgi_maks_fark"]
        dsat.append("| %s | %.3g | %.3g | %.3g | %s | %s |" % (k, f["dU_L2"], f["dU_maks"], f["dp_L2"], bo, bf))
    metin = "## Koşular\n\n" + "\n".join(satir) + "\n\n## Oranlar (>1: OSCAR daha hızlı / daha az bellek)\n\n" + \
        "\n".join(oran) + ("\n\n## Etiketli OpenFOAM koşuları (ör. SIMPLEC) ve OSCAR SIMPLE\n\n" + "\n".join(ek)
                             if len(ek) > 2 else "") + "\n\n## Sonuç farkı\n\n" + "\n".join(dsat) + "\n"
    print(metin)
    if md:
        open(md, "w").write(metin)
    if js:
        json.dump({"kosular": kayit, "farklar": farklar}, open(js, "w"), indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
