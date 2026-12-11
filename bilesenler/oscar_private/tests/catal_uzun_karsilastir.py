#!/usr/bin/env python3
"""OSCAR Private — çatal SST uzun koşu: seri ↔ paralel İSTATİSTİKSEL eşdeğerlik karşılaştırıcısı (İP-8b7 sonrası).

Kullanım:
  python3 -B tests/catal_uzun_karsilastir.py --ser KOK --par ETIKET=KOK [--par ...] [--ser-snap KOK ...]
        [--band 500] [--esik 0.2] [--rho 1.225] [--json cikti.json] [--bolge-ag POLYMESH]
  KOK         bir vakanın kökü: postProcessing/<rapor>/0/*.dat, out/summary.json, <N>/ (OpenFOAM ascii alanlar).
              Küme (TCP/MPI) koşusunda KOK/<N>/ = `--reconstruct` çıktısı olmalıdır.
  --ser       seri referans koşu (en büyük sayısal dizin = son iterasyon alanları)
  --par       paralel koşular (--np N, MPI P=N ...); etiket keyfi (np4, mpi4, mpi8)
  --ser-snap  seri koşunun ÖNEKİ (daha az iterasyonlu, örn. 1900) koşu kökleri: seri vakanın kendi zaman salınımı
              (alan farkı ölçeği); yoksa bölge analizi yalnız eksen dilimleriyle yapılır
  --band      son N iterasyon bandı (varsayılan 500)       --esik  kabul eşiği (|Δort| <= esik·σ; varsayılan 0.2)
  --bolge-ag  polyMesh dizini (hücre merkezi için; ikili OpenFOAM, label=32, scalar=64): x ekseni dilimleri

Rapor serileri (output.reports, her iterasyon): debi_kat2, debi_ana, debi_giris (sum(phi)), p_giris (alan ort. p), kuvvet
(toplam/basınç/viskoz), k_hacim. Türetilen: oran_kat2 = debi_kat2/|debi_giris|, p_giris_Pa = p·rho (kinematik basınç),
F_visk = |viskoz kuvvet| (duvar kayma kuvveti), tau_ort = F_visk/A_duvar (A = Σ duvar yama alanı; surfaceFieldValue başlığı yok
ise summary.json'dan), yPlus: yalnız koşu sonu (summary.json patches[].yplus_avg/max).

KABUL ÖLÇÜTÜ (istatistiksel eşdeğerlik): her anahtar ölçüt için |ort_par − ort_seri| <= esik·σ, σ = sqrt((σ_s²+σ_p²)/2) (bant
örnek standart sapması). Ek bilgi: parça-ortalama (batch-means, 10 parça) standart hatasıyla z değeri ve seri koşunun KENDİ
iki bandı (son N / önceki N) arasındaki ortalama farkı. Çıkış 0: tüm paralel koşular için tüm anahtar ölçütler geçti; 1: en az
biri kaldı; 2: kullanım hatası.
Yalnız standart kütüphane + numpy.
"""
import argparse
import glob
import json
import math
import os
import re
import sys

sys.dont_write_bytecode = True
import numpy as np

ANAHTAR = ["oran_kat2", "p_giris_Pa", "F_visk", "debi_ana_oran"]


# ------------------------------------------------------------------ rapor serileri
def dat_oku(yol):
    """postProcessing .dat -> (iterasyon[], değerler[n, k]) (vektörler düzleştirilir)."""
    it, v = [], []
    for s in open(yol, encoding="utf-8", errors="replace"):
        if s.startswith("#") or not s.strip():
            continue
        t = s.replace("(", " ").replace(")", " ").split()
        it.append(int(float(t[0])))
        v.append([float(x) for x in t[1:]])
    return np.array(it), np.array(v)


def rapor_dat(kok, ad):
    g = sorted(glob.glob(os.path.join(kok, "postProcessing", ad, "*", "*.dat")))
    if not g:
        raise FileNotFoundError("rapor yok: %s/postProcessing/%s" % (kok, ad))
    return g[-1]


def alan_duvar(kok):
    """Duvar yama alanı toplamı (m²): force.dat başlığında yok; summary.json patches[].area (type wall)."""
    s = json.load(open(os.path.join(kok, "out", "summary.json")))
    a = 0.0
    for p in s.get("patches", []):
        if str(p.get("type", "")).startswith("wall"):
            a += float(p.get("area", 0.0))
    return a, s


def seriler(kok, rho):
    d = {}
    _, qk = dat_oku(rapor_dat(kok, "debi_kat2"))
    _, qa = dat_oku(rapor_dat(kok, "debi_ana"))
    _, qg = dat_oku(rapor_dat(kok, "debi_giris"))
    it, p = dat_oku(rapor_dat(kok, "p_giris"))
    _, f = dat_oku(rapor_dat(kok, "kuvvet"))
    _, kh = dat_oku(rapor_dat(kok, "k_hacim"))
    A, s = alan_duvar(kok)
    d["iter"] = it
    d["oran_kat2"] = qk[:, 0] / np.abs(qg[:, 0])
    d["debi_ana_oran"] = qa[:, 0] / np.abs(qg[:, 0])
    d["p_giris_Pa"] = p[:, 0] * rho
    fv = f[:, 6:9]                           # total(3) basınç(3) viskoz(3)
    d["F_visk"] = np.sqrt((fv ** 2).sum(1))
    d["F_toplam_x"] = f[:, 0]
    d["tau_ort_Pa"] = d["F_visk"] / A if A > 0 else d["F_visk"] * float("nan")
    d["k_hacim"] = kh[:, 0]
    return d, s


def bant_ist(x, n):
    b = x[-n:]
    return float(b.mean()), float(b.std(ddof=1)), float(b.max() - b.min())


def batch_se(x, nb=10):
    m = len(x) // nb
    bm = x[len(x) - m * nb:].reshape(nb, m).mean(1)
    return float(bm.std(ddof=1) / math.sqrt(nb))


# ------------------------------------------------------------------ alanlar
def son_zaman(kok):
    z = [d for d in os.listdir(kok) if re.fullmatch(r"\d+", d) and d != "0" and os.path.isdir(os.path.join(kok, d))]
    if not z:
        raise FileNotFoundError("zaman dizini yok: " + kok)
    return max(z, key=int)


LISTE = re.compile(rb"internalField\s+nonuniform\s+List<(scalar|vector)>\s*(\d+)\s*\(", re.S)


def alan_oku(yol):
    b = open(yol, "rb").read()
    m = LISTE.search(b)
    if not m:
        return None
    nc = 1 if m.group(1) == b"scalar" else 3
    n = int(m.group(2))
    j = m.end()
    k = b.index(b"\n)", j)
    txt = b[j:k].replace(b"(", b" ").replace(b")", b" ")
    v = np.fromstring(txt, sep=" ")
    if v.size != n * nc:
        raise ValueError("%s: liste boyu %d != %d" % (yol, v.size, n * nc))
    return v.reshape(n, nc)


def alanlar(kok, ad=("U", "p", "k", "omega", "nut")):
    z = son_zaman(kok)
    out = {}
    for a in ad:
        y = os.path.join(kok, z, a)
        if os.path.isfile(y):
            v = alan_oku(y)
            if v is not None:
                out[a] = v
    return z, out


def hucre_merkezi(pm):
    """Yaklaşık hücre merkezi: hücrenin yüz-nokta-ortalamalarının ortalaması (ikili polyMesh)."""
    def ham(ad):
        b = open(os.path.join(pm, ad), "rb").read()
        h = b.index(b"\n}\n") + 3
        return b, h

    def liste(b, h, dt, katsayi):
        m = re.compile(rb"\n(\d+)\n\(").search(b, h)
        n = int(m.group(1))
        v = np.frombuffer(b, dtype=dt, count=n * katsayi, offset=m.end())
        return v, m.end() + n * katsayi * np.dtype(dt).itemsize

    b, h = ham("points")
    pts, _ = liste(b, h, "<f8", 3)
    pts = pts.reshape(-1, 3)
    b, h = ham("faces")
    off, e = liste(b, h, "<i4", 1)
    m = re.compile(rb"\n?(\d+)\n\(").search(b, e)
    n2 = int(m.group(1))
    lab = np.frombuffer(b, dtype="<i4", count=n2, offset=m.end())
    nf = len(off) - 1
    fc = np.zeros((nf, 3))
    cnt = np.diff(off)
    idx = np.repeat(np.arange(nf), cnt)
    np.add.at(fc, idx, pts[lab])
    fc /= cnt[:, None]
    b, h = ham("owner")
    own, _ = liste(b, h, "<i4", 1)
    b, h = ham("neighbour")
    nei, _ = liste(b, h, "<i4", 1)
    nc = int(own.max()) + 1
    c = np.zeros((nc, 3))
    k = np.zeros(nc)
    np.add.at(c, own, fc[:len(own)]); np.add.at(k, own, 1.0)
    np.add.at(c, nei, fc[:len(nei)]); np.add.at(k, nei, 1.0)
    return c / k[:, None]


def vek(a):
    return np.sqrt((a ** 2).sum(1)) if a.shape[1] == 3 else np.abs(a[:, 0])


def alan_fark(ref, par, ol=None, xc=None):
    """Alan başına: L∞/ölçek, RMS/ölçek (ölçek = ref'in maks |.|); ol (seri zaman salınımı |Δ|) ve x dilimleri bölgeleri."""
    sonuc = {}
    for a in ref:
        if a not in par or ref[a].shape != par[a].shape:
            continue
        d = vek(par[a] - ref[a])
        olc = max(float(vek(ref[a]).max()), 1e-300)
        r = {"Linf_bagil": float(d.max() / olc), "RMS_bagil": float(math.sqrt((d ** 2).mean()) / olc),
             "ort_bagil": float(d.mean() / olc)}
        if ol is not None and a in ol:
            t = vek(ol[a])                       # seri zaman salınımı (aynı alan, iki seri zaman)
            q = np.quantile(t, [0.5, 0.9, 0.99])
            kutular = [("t<=medyan", t <= q[0]), ("medyan..%90", (t > q[0]) & (t <= q[1])),
                       ("%90..%99", (t > q[1]) & (t <= q[2])), ("ilk%1", t > q[2])]
            bol = {}
            for ad, mk in kutular:
                if mk.any():
                    bol[ad] = {"hucre": int(mk.sum()), "RMS_fark_bagil": float(math.sqrt((d[mk] ** 2).mean()) / olc),
                               "RMS_seri_salinim_bagil": float(math.sqrt((t[mk] ** 2).mean()) / olc),
                               "enerji_payi": float((d[mk] ** 2).sum() / max((d ** 2).sum(), 1e-300))}
            r["salinim_bolgeleri"] = bol
        if xc is not None:
            e = np.linspace(xc[:, 0].min(), xc[:, 0].max(), 9)
            bol = {}
            for i in range(8):
                mk = (xc[:, 0] >= e[i]) & ((xc[:, 0] < e[i + 1]) if i < 7 else (xc[:, 0] <= e[i + 1]))
                if mk.any():
                    bol["x[%.4g,%.4g]" % (e[i], e[i + 1])] = {
                        "hucre": int(mk.sum()), "RMS_fark_bagil": float(math.sqrt((d[mk] ** 2).mean()) / olc),
                        "enerji_payi": float((d[mk] ** 2).sum() / max((d ** 2).sum(), 1e-300))}
            r["x_dilimleri"] = bol
        sonuc[a] = r
    return sonuc


# ------------------------------------------------------------------ ana
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ser", required=True)
    ap.add_argument("--par", action="append", default=[], metavar="ETIKET=KOK")
    ap.add_argument("--ser-snap", action="append", default=[])
    ap.add_argument("--band", type=int, default=500)
    ap.add_argument("--esik", type=float, default=0.2)
    ap.add_argument("--rho", type=float, default=1.225)
    ap.add_argument("--json")
    ap.add_argument("--bolge-ag")
    a = ap.parse_args()
    if not a.par:
        print("HATA: en az bir --par ETIKET=KOK gerekli")
        return 2
    N = a.band
    ds, ss = seriler(a.ser, a.rho)
    n = len(ds["iter"])
    if n < 2 * N:
        print("UYARI: seri koşu %d iterasyon; 'önceki bant' karşılaştırması için 2·band gerekir" % n)
    rapor = {"band": N, "esik_sigma": a.esik, "iterasyon_seri": n, "seri": a.ser, "paralel": {}}
    metrikler = ["oran_kat2", "debi_ana_oran", "p_giris_Pa", "F_visk", "tau_ort_Pa", "F_toplam_x", "k_hacim"]
    sem = {}
    for m in metrikler:
        mu, sd, pp = bant_ist(ds[m], N)
        sem[m] = {"ort": mu, "std": sd, "pp": pp}
        if n >= 2 * N:
            b0 = ds[m][-2 * N:-N]
            sem[m]["onceki_bant_ort"] = float(b0.mean())
            sem[m]["kendi_bant_farki_sigma"] = float((mu - b0.mean()) / sd) if sd > 0 else 0.0
    rapor["seri_bant"] = sem
    print("SERİ  %s  (%d it)  son %d iterasyon bandı" % (a.ser, n, N))
    for m in metrikler:
        s = sem[m]
        print("  %-14s ort %.6g  σ %.3g  pp %.3g%s" % (m, s["ort"], s["std"], s["pp"],
              ("  | önceki bant farkı %+.3gσ" % s["kendi_bant_farki_sigma"]) if "kendi_bant_farki_sigma" in s else ""))
    ref_a, ref = None, None
    try:
        ref_z, ref = alanlar(a.ser)
    except FileNotFoundError:
        ref = None
    ol = None
    if ref and a.ser_snap:
        for sk in a.ser_snap:
            try:
                zz, sn = alanlar(sk)
            except FileNotFoundError:
                continue
            ol = {k: ref[k] - sn[k] for k in ref if k in sn and ref[k].shape == sn[k].shape}
            rapor["ser_snap"] = {"kok": sk, "zaman": zz}
            break
    xc = None
    if a.bolge_ag:
        xc = hucre_merkezi(a.bolge_ag)
    kalan = 0
    for tanim in a.par:
        et, kok = tanim.split("=", 1)
        dp, sp = seriler(kok, a.rho)
        npar = len(dp["iter"])
        r = {"kok": kok, "iterasyon": npar, "metrikler": {}, "gecti": True}
        print("\nPARALEL %s  (%d it)" % (et, npar))
        print("  %-14s %-12s %-12s %-10s %-10s %-9s %-8s %-12s %s" % ("metrik", "ort_seri", "ort_par", "σ_havuz", "Δ/σ", "z(batch)", "<=%.2gσ" % a.esik, "σ_par/σ_seri", "r(seri,par)"))
        for m in metrikler:
            mu_p, sd_p, pp_p = bant_ist(dp[m], N)
            mu_s, sd_s = sem[m]["ort"], sem[m]["std"]
            sg = math.sqrt((sd_s ** 2 + sd_p ** 2) / 2)
            dm = mu_p - mu_s
            se = math.sqrt(batch_se(ds[m][-N:]) ** 2 + batch_se(dp[m][-N:]) ** 2)
            ds_ = dm / sg if sg > 0 else 0.0
            ok = abs(ds_) <= a.esik
            r["metrikler"][m] = {"ort_par": mu_p, "std_par": sd_p, "pp_par": pp_p, "fark": dm, "fark_sigma": ds_,
                                 "z_batch": (dm / se if se > 0 else 0.0), "gecti": bool(ok),
                                 "std_orani": (sd_p / sd_s if sd_s > 0 else float("nan")),
                                 "korelasyon_bant": float(np.corrcoef(ds[m][-N:], dp[m][-N:])[0, 1]) if npar >= N else float("nan")}
            if m in ANAHTAR + ["tau_ort_Pa"] and m != "tau_ort_Pa":
                r["gecti"] = r["gecti"] and ok
            print("  %-14s %-12.6g %-12.6g %-10.3g %-+10.3f %-+9.2f %-8s %-12.2f %+.2f" % (m, mu_s, mu_p, sg, ds_, r["metrikler"][m]["z_batch"],
                  "EVET" if ok else "HAYIR", r["metrikler"][m]["std_orani"], r["metrikler"][m]["korelasyon_bant"]))
        # y+ (yalnız koşu sonu)
        yp = {}
        for tag, s in (("seri", ss), (et, sp)):
            for p in s.get("patches", []):
                if str(p.get("type", "")).startswith("wall") and "yplus_avg" in p:
                    yp.setdefault(p["name"], {})[tag] = (p["yplus_avg"], p.get("yplus_max"))
        r["yplus_son"] = yp
        for pn, v in yp.items():
            print("  yPlus(son) %-8s seri avg/max %s  par %s" % (pn, v.get("seri"), v.get(et)))
        try:
            pz, par = alanlar(kok)
            if ref and par:
                r["alan_fark"] = alan_fark(ref, par, ol, xc)
                print("  alan farkı (zaman %s ↔ %s):" % (ref_z, pz))
                for k, v in r["alan_fark"].items():
                    print("    %-6s L∞/ölçek %.3e  RMS/ölçek %.3e" % (k, v["Linf_bagil"], v["RMS_bagil"]))
                    for bn, bv in v.get("salinim_bolgeleri", {}).items():
                        print("        salınım %-12s hücre %6d  RMS fark %.2e  seri salınımı %.2e  enerji payı %.3f" % (
                            bn, bv["hucre"], bv["RMS_fark_bagil"], bv["RMS_seri_salinim_bagil"], bv["enerji_payi"]))
                    if k in ("U", "p"):
                        for bn, bv in v.get("x_dilimleri", {}).items():
                            print("        %-22s hücre %6d  RMS fark %.2e  enerji payı %.3f" % (bn, bv["hucre"], bv["RMS_fark_bagil"], bv["enerji_payi"]))
        except FileNotFoundError as e:
            print("  alan karşılaştırması atlandı: %s" % e)
        print("  KARAR %s: %s" % (et, "İSTATİSTİKSEL EŞDEĞER" if r["gecti"] else "EŞDEĞER DEĞİL"))
        if not r["gecti"]:
            kalan += 1
        rapor["paralel"][et] = r
    if a.json:
        json.dump(rapor, open(a.json, "w"), indent=1, ensure_ascii=False)
    return 1 if kalan else 0


if __name__ == "__main__":
    sys.exit(main())
