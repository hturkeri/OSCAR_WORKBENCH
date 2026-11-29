"""BL -> çekirdek geçişi (arayüz) ölçümleri ve bölge süzgeci; tools/poly_denetim.py tarafından kullanılır.

Tanımlar (docs/poly_denetim.md bölüm 14):
  * BL hücresi: tools/bl_olcum.py sıkı prizma sütun yürüyüşünde tanınan hücre (duvar yamalarından).
  * Son katman prizması: üst kapak yüzü bir İÇ yüz olan ve o yüzün öbür tarafındaki hücre BL hücresi OLMAYAN tanınan
    hücre.  Arayüz yüzü = bu üst kapak yüzü (her sütunda en çok bir).  BL hücresi ile çekirdek hücresi arasındaki
    diğer iç yüzler "yan temas" olarak ayrıca sayılır.
  * Halka 1: son katman prizmasıyla YÜZ paylaşan çekirdek hücreleri; halka k: halka k-1 ile yüz paylaşan, daha önce
    etiketlenmemiş çekirdek hücreleri.
  * Arayüz yüzü başına: n_cap = yüzün çekirdeğe bakan birim normali; t_N = |(c_ust - c_alt).n_cap| (son katman
    prizmasının duvar tarafı ve kapak tarafı yüz merkezleri); h_cap iki tanımla: sqrt(|A_cap|) ve kapak yüzünün
    ortalama kenar uzunluğu; c_BL, c_core hacim merkezleri; d = c_core - c_BL; d_n = |d.n_cap|;
    d_t = |d - (d.n_cap) n_cap|; R = max(V_BL/V_core, V_core/V_BL).  Biçim: prizma en-boy h_cap/t_N, çekirdek
    h_eq/h_cap (h_eq = (6 sqrt2 V)^(1/3), eşdeğer düzgün tet kenarı; gerçek kenar değil).
  * Yönlü oran ve eşdeğer uzunluklar (docs/kap_gecisi.md): q = V_core / V_BL, R = max(q, 1/q), l_poly = V_core / A_cap,
    t_BL_es = V_BL / A_cap (aynı ortak alanla q = l_poly / t_BL_es tamdır; l_poly bir kenar ya da merkez uzaklığı
    değildir).  V <= 0 olan çift ayrı sayılır (gecersiz), mutlak değer alınmaz.  Yan temas yüzleri (kapak olmayan
    BL-çekirdek yüzleri) kendi dağılımıyla ayrı verilir, kapak dağılımına katılmaz.
  Bu büyüklüklerin "iyi" aralıkları proje seçimidir; burada yalnız raporlanır, yargılanmaz.

Bölge: 'kutu:xmin,ymin,zmin,xmax,ymax,zmax' veya 'silindir:ax,ay,az,ox,oy,oz,r_ic,r_dis,s_min,s_max' (eksen
yönü, eksen üzerinde bir nokta, radyal aralık, eksen boyunca o noktadan uzaklık aralığı); mesh biriminde.  Hücre
merkezi (hacim merkezi) / yüz merkezi bölgedeyse hücre / yüz bölgededir.
"""
from __future__ import annotations

import numpy as np

import poly_denetim as pd


# ================================================================================================ bölge
def bolge_coz(s):
    if s is None:
        return None
    if isinstance(s, dict):
        return s
    tur, _, v = s.partition(":")
    x = [float(t) for t in v.split(",")]
    if tur == "kutu" and len(x) == 6:
        return {"tur": "kutu", "min": x[:3], "max": x[3:], "metin": s}
    if tur == "silindir" and len(x) == 10:
        ax = np.array(x[:3])
        return {"tur": "silindir", "eksen": (ax / np.linalg.norm(ax)).tolist(), "nokta": x[3:6], "r_ic": x[6],
                "r_dis": x[7], "s_min": x[8], "s_max": x[9], "metin": s}
    raise ValueError(f"bölge biçimi: kutu:xmin,ymin,zmin,xmax,ymax,zmax | "
                     f"silindir:ax,ay,az,ox,oy,oz,r_ic,r_dis,s_min,s_max  (verilen: {s})")


def bolge_icinde(b, X):
    X = np.asarray(X, float)
    if b is None:
        return np.ones(len(X), bool)
    if b["tur"] == "kutu":
        return np.all((X >= np.array(b["min"])) & (X <= np.array(b["max"])), axis=1)
    a, o = np.array(b["eksen"]), np.array(b["nokta"])
    d = X - o
    s = d @ a
    r = np.linalg.norm(d - s[:, None] * a, axis=1)
    return (r >= b["r_ic"]) & (r <= b["r_dis"]) & (s >= b["s_min"]) & (s <= b["s_max"])


# ================================================================================================ analiz
def _stat(v, ids=None, en_kotu=5):
    return pd._yuzdelik(v, ids, en_kotu)


def son_katman(mesh, sutun):
    """Son katman prizmaları ve arayüz yüzleri.  Döndürür dict: i (sutun satırları), yuz, bl_hucre, cekirdek_hucre,
    bm (BL maskesi), son (son katman maskesi), yan_temas (sayı)."""
    m = mesh
    ni, nc = m.n_internal, m.n_cells
    own, nei = m.owner, m.neighbour
    cell, ust = sutun["hucre"], sutun["ust_kapak"]
    bm = np.zeros(nc, bool)
    bm[cell] = True
    okk = (ust >= 0) & (ust < ni)
    other = np.full(len(cell), -1, np.int64)
    u = ust[okk]
    other[okk] = np.where(own[u] == cell[okk], nei[np.minimum(u, max(ni - 1, 0))], own[u])
    son = okk & (other >= 0)
    son[son] = ~bm[other[son]]
    i_son = np.flatnonzero(son)
    _, first = np.unique(ust[i_son], return_index=True)   # aynı yüz iki sütunda görünürse bir kez
    i_son = i_son[first]
    son_hucre = np.zeros(nc, bool)
    son_hucre[cell[i_son]] = True
    yan = 0
    if ni:
        bc = bm[own[:ni]] != bm[nei]
        bc[ust[i_son]] = False
        yan = int(bc.sum())
    return {"i": i_son, "yuz": ust[i_son], "bl_hucre": cell[i_son], "cekirdek_hucre": other[i_son], "bm": bm,
            "son": son_hucre, "yan_temas": yan}


def halka_etiketleri(mesh, bm, son_hucre, halka_sayisi=3):
    """Hücre etiketi: -1 BL (son katman değil), 0 son katman prizması, 1..K çekirdek halkası (yüz komşuluğu),
    K+1 daha derin çekirdek.  Döndürür (etiket dizisi, {etiket: ad})."""
    m = mesh
    ni, nc = m.n_internal, m.n_cells
    own, nei = m.owner, m.neighbour
    K = halka_sayisi
    lab = np.full(nc, K + 1, np.int64)
    lab[bm] = -1
    lab[son_hucre] = 0
    front = son_hucre.copy()
    for k in range(1, K + 1):
        if not ni:
            break
        a1 = front[own[:ni]] & (lab[nei] == K + 1)
        a2 = front[nei] & (lab[own[:ni]] == K + 1)
        new = np.zeros(nc, bool)
        new[nei[a1]] = True
        new[own[:ni][a2]] = True
        lab[new] = k
        front = new
        if not new.any():
            break
    ad = {-1: "bl", 0: "bl_son"}
    ad.update({k: f"h{k}" for k in range(1, K + 1)})
    ad[K + 1] = "cekirdek_derin"
    return lab, ad


def analiz(mesh, yg, hm, V, sutun, bolge=None, halka_sayisi=3, en_kotu=10, R_esikler=(1.2, 1.5, 2.0, 3.0, 5.0, 10.0)):
    m = mesh
    ni, nc = m.n_internal, m.n_cells
    own, nei = m.owner, m.neighbour
    sk = son_katman(m, sutun)
    i_son, f, cb, cc, bm, son_hucre = sk["i"], sk["yuz"], sk["bl_hucre"], sk["cekirdek_hucre"], sk["bm"], sk["son"]
    yan_temas = sk["yan_temas"]
    alt, wk, wall_patch = sutun["alt_kapak"], sutun["yuruyen"], sutun["yuruyen_yama"]
    # geometri
    A = yg.A[f]
    am = yg.alan[f]
    sgn = np.where(own[f] == cb, 1.0, -1.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        n = A * (sgn / np.where(am > 0, am, np.nan))[:, None]
    tN = np.abs(pd._dot(yg.cf[f] - yg.cf[alt[i_son]], n))
    h_sq = np.sqrt(am)
    h_ke = yg.cevre[f] / yg.sz[f]
    d = hm.merkez[cc] - hm.merkez[cb]
    dn_s = pd._dot(d, n)
    dn = np.abs(dn_s)
    dt = pd._norm(d - dn_s[:, None] * n)
    R = pd.hacim_orani(V[cb], V[cc])
    gecerli = (V[cb] > 0) & (V[cc] > 0) & (am > 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        q_yon = np.where(gecerli, V[cc] / V[cb], np.nan)
        l_poly = np.where(gecerli, V[cc] / am, np.nan)
        t_es = np.where(gecerli, V[cb] / am, np.nan)
    heq_core = pd.esdeger_tet_kenari(V[cc])
    with np.errstate(invalid="ignore", divide="ignore"):
        olc = {"R": R, "dn_tN": dn / tN, "dt_hcap_sqrtA": dt / h_sq, "dt_hcap_kenar": dt / h_ke,
               "t_N": tN, "h_cap_sqrtA": h_sq, "h_cap_kenar": h_ke,
               "prizma_en_boy_sqrtA": h_sq / tN, "prizma_en_boy_kenar": h_ke / tN,
               "cekirdek_heq_hcap_sqrtA": heq_core / h_sq, "cekirdek_heq_hcap_kenar": heq_core / h_ke,
               "dn_isaretli_tN": dn_s / tN, "q": q_yon, "l_poly": l_poly, "t_BL_es": t_es}
    yama = wall_patch[wk[i_son]]
    lab, ad = halka_etiketleri(m, bm, son_hucre, halka_sayisi)
    hg = pd.hacim_gecisi(own[:ni], nei, V, nc, eps=1e-300)  # yalnız fiziksel R/SC kullanılır
    SC = np.where(hg["komsu_yok"], np.nan, hg["SC"])
    cin = bolge_icinde(bolge, hm.merkez) if bolge else None
    fin_all = bolge_icinde(bolge, yg.cf) if bolge else None
    tan = __doc__.split("Tanımlar (docs/poly_denetim.md bölüm 14):")[1].split("Bölge:")[0]
    tan = [" ".join(x.split()) for x in tan.split("  * ") if x.strip()]
    out = {"tanimlar": tan,
           "bolge": bolge, "halka_sayisi": halka_sayisi,
           "sayilar": {"bl_hucre": int(bm.sum()), "son_katman_prizma": int(son_hucre.sum()),
                       "arayuz_yuz": int(len(f)), "yan_temas_yuz": yan_temas,
                       "halka_hucre": {ad[k]: int(np.count_nonzero(lab == k)) for k in sorted(ad)}},
           "arayuz": {}, "halkalar": {}}
    kapsam = {"tum": None}
    if bolge:
        kapsam["bolge"] = (fin_all, cin)
    for kad, kap in kapsam.items():
        fsel = np.ones(len(f), bool) if kap is None else kap[0][f]
        grp = {"tum_yamalar": fsel}
        for pi in np.unique(yama):
            grp["yama:" + m.patches[pi].name] = fsel & (yama == pi)
        a_out = {}
        for g, sel in grp.items():
            ids = f[sel]
            e = {"yuz": int(sel.sum())}
            for k, v in olc.items():
                e[k] = _stat(v[sel], ids, en_kotu if k in ("R", "dn_tN", "dt_hcap_sqrtA") else 0)
            e["R_esik_ustu"] = {pd._k(x): int(np.count_nonzero(olc["R"][sel] > x)) for x in R_esikler}
            e["q_esik_ustu"] = {pd._k(x): int(np.count_nonzero(olc["q"][sel] > x)) for x in R_esikler}
            e["gecersiz"] = int(np.count_nonzero(~gecerli[sel]))
            for k in ("q", "R"):
                w = olc[k][sel]
                w = w[np.isfinite(w)]
                e[k]["p95"] = float(np.percentile(w, 95)) if len(w) else None
            a_out[g] = e
        out["arayuz"][kad] = a_out
        # yan temas: kapak olmayan BL-çekirdek iç yüzleri (katman sonlanması çevresi); kapak dağılımına katılmaz
        if ni:
            bc = bm[own[:ni]] != bm[nei]
            bc[f] = False
            if kap is not None:
                bc &= kap[0][:ni]
            yf = np.flatnonzero(bc)
            yb = np.where(bm[own[yf]], own[yf], nei[yf])
            yc = np.where(bm[own[yf]], nei[yf], own[yf])
            ok = (V[yb] > 0) & (V[yc] > 0)
            with np.errstate(invalid="ignore", divide="ignore"):
                yq = np.where(ok, V[yc] / V[yb], np.nan)
            ey = {"yuz": int(len(yf)), "gecersiz": int(np.count_nonzero(~ok)), "q": _stat(yq, yf, en_kotu),
                  "q_esik_ustu": {pd._k(x): int(np.count_nonzero(yq > x)) for x in R_esikler}}
            w = yq[np.isfinite(yq)]
            ey["q"]["p95"] = float(np.percentile(w, 95)) if len(w) else None
            out.setdefault("yan_temas", {})[kad] = ey
        # halkalar
        csel = np.ones(nc, bool) if kap is None else kap[1]
        h_out = {"SC": {}, "R": {}, "V": {}}
        for k in sorted(ad):
            ids = np.flatnonzero((lab == k) & csel)
            h_out["SC"][ad[k]] = _stat(SC[ids], ids, en_kotu)
            h_out["V"][ad[k]] = {"min": float(V[ids].min()) if len(ids) else None,
                                 "max": float(V[ids].max()) if len(ids) else None, "n": int(len(ids))}
        if ni:
            la, lb = lab[own[:ni]], lab[nei]
            lo, hi = np.minimum(la, lb), np.maximum(la, lb)
            fs = np.ones(ni, bool) if kap is None else kap[0][:ni]
            for a_ in sorted(ad):
                for b_ in sorted(ad):
                    if b_ < a_:
                        continue
                    sel = (lo == a_) & (hi == b_) & fs
                    if not sel.any():
                        continue
                    ids = np.flatnonzero(sel)
                    e = _stat(hg["R"][ids], ids, en_kotu)
                    e["esik_ustu"] = {pd._k(x): int(np.count_nonzero(hg["R"][ids] > x)) for x in R_esikler}
                    h_out["R"][f"{ad[a_]}-{ad[b_]}"] = e
        out["halkalar"][kad] = h_out
    return out


# ================================================================================================ Markdown
def markdown(a):
    f = pd._f
    L = ["\n## BL → çekirdek arayüzü\n"] + ["- " + t for t in a["tanimlar"]] + [""]
    s = a["sayilar"]
    L.append(f"BL hücresi {s['bl_hucre']}, son katman prizması {s['son_katman_prizma']}, arayüz yüzü {s['arayuz_yuz']}, "
             f"yan temas yüzü {s['yan_temas_yuz']}; halka hücre sayıları {s['halka_hucre']}.")
    if a.get("bolge"):
        L.append(f"\nBölge: `{a['bolge'].get('metin')}` (mesh biriminde; hücre/yüz merkezi bölgedeyse içeride).")
    for kad, grp in a["arayuz"].items():
        L.append(f"\n### Arayüz yüzleri — {'bütün mesh' if kad == 'tum' else 'bölge içi'}\n")
        L.append("| yama | yüz | büyüklük | P50 | P90 | P99 | P99.9 | min | max |\n|---|---|---|---|---|---|---|---|---|")
        for g, e in grp.items():
            if not e["yuz"]:
                continue
            for k in ("q", "l_poly", "t_BL_es", "R", "dn_tN", "dt_hcap_sqrtA", "dt_hcap_kenar", "prizma_en_boy_sqrtA", "cekirdek_heq_hcap_sqrtA",
                      "t_N", "h_cap_sqrtA"):
                d = e[k]
                L.append(f"| {g} | {e['yuz']} | {k} | {f(d.get('p50'))} | {f(d.get('p90'))} | {f(d.get('p99'))} | "
                         f"{f(d.get('p99_9'))} | {f(d.get('min'))} | {f(d.get('max'))} |")
        L.append("\nArayüzde R > eşik: " + "; ".join(
            f"{g}: " + ", ".join(f">{float(x):g}: {v}" for x, v in e["R_esik_ustu"].items()) for g, e in grp.items()
            if e["yuz"]))
    for kad, e in a.get("yan_temas", {}).items():
        d = e["q"]
        L.append(f"\nYan temas yüzleri ({'bütün mesh' if kad == 'tum' else 'bölge içi'}; kapak DEĞİL, ayrı dağılım): "
                 f"{e['yuz']} yüz, geçersiz {e['gecersiz']}; q P50 {f(d.get('p50'))}, P90 {f(d.get('p90'))}, "
                 f"P95 {f(d.get('p95'))}, P99 {f(d.get('p99'))}, max {f(d.get('max'))}.")
    for kad, h in a["halkalar"].items():
        L.append(f"\n### Halkalara göre hacim geçişi — {'bütün mesh' if kad == 'tum' else 'bölge içi'}\n")
        L.append("| hücre etiketi | n | V_min | V_max | SC P50 | P90 | P99 | P99.9 | max |\n|---|---|---|---|---|---|---|---|---|")
        for k, d in h["SC"].items():
            v = h["V"][k]
            L.append(f"| {k} | {v['n']} | {f(v['min'])} | {f(v['max'])} | {f(d.get('p50'))} | {f(d.get('p90'))} | "
                     f"{f(d.get('p99'))} | {f(d.get('p99_9'))} | {f(d.get('max'))} |")
        if h["R"]:
            thr = list(next(iter(h["R"].values()))["esik_ustu"])
            L.append("\n| yüz çifti | yüz | R P50 | P90 | P99 | P99.9 | max |" + "".join(f" >{float(x):g} |" for x in thr)
                     + "\n|" + "---|" * (7 + len(thr)))
            for k, d in h["R"].items():
                L.append(f"| {k} | {d['n']} | {f(d.get('p50'))} | {f(d.get('p90'))} | {f(d.get('p99'))} | "
                         f"{f(d.get('p99_9'))} | {f(d.get('max'))} |" + "".join(f" {d['esik_ustu'][x]} |" for x in thr))
    return "\n".join(L) + "\n"


# ================================================================================================ üretim kaydı
def _dag(v):
    """Backend [CAPTRANS] satırlarıyla aynı yüzdelik tanımı (sıralı dizide doğrusal ara değer)."""
    v = np.asarray(v, float)
    v = np.sort(v[np.isfinite(v)])
    if not len(v):
        return {"n": 0}
    p = np.percentile(v, [10, 50, 90, 95, 99])
    return {"n": int(len(v)), "p10": float(p[0]), "p50": float(p[1]), "p90": float(p[2]), "p95": float(p[3]),
            "p99": float(p[4]), "max": float(v[-1]), "ort": float(v.mean()),
            **{f"ust_{x:g}": int(np.count_nonzero(v > x)) for x in (1.5, 2, 3, 5, 10)}}


def uretim_kaydi(mesh, yg, V, csv_yolu, bolge=None, sutun=None, olcek=1.0):
    """Backend'in yazdığı kap kaydını (kap_arayuz.csv; üretim etiketleri: kap / yan, sütun, katman, yama) yazılan mesh
    üzerinde BAĞIMSIZ yeniden ölçer: her satır için hacimler ve ortak alan mesh dosyalarından hesaplanır, q ve R
    kayıttaki değerle karşılaştırılır; dağılımlar kayıt etiketleriyle (kap, yan, yama, dar, düz / kenar) verilir.
    olcek: kayıt (geometri birimi) -> mesh birimi uzunluk çarpanı (polyMesher_kayit.json "birim.olcek"); q ve R
    boyutsuzdur, alan ve l_poly / t_BL_es karşılaştırması bu çarpanla yapılır (tablo geometri biriminde verilir).
    sutun verilirse aracın kendi kapak tanıması (sıkı prizma yürüyüşü) ile üretim etiketleri de karşılaştırılır."""
    import csv
    m = mesh
    ni = m.n_internal
    own, nei = m.owner, m.neighbour
    rows = list(csv.DictReader(open(csv_yolu)))
    n = len(rows)
    tur = np.array([r["tur"] for r in rows])
    cb = np.array([int(r["bl_hucre"]) for r in rows])
    cc = np.array([int(r["cekirdek_hucre"]) for r in rows])
    yuzler = [[int(x) for x in r["yuzler"].split(";")] for r in rows]
    A = np.array([float(yg.alan[fl].sum()) for fl in yuzler]) / olcek ** 2   # geometri biriminde
    V = np.asarray(V, float) / olcek ** 3
    hata = {"yuz_ic_degil": 0, "yuz_cifti_uyusmuyor": 0}
    for i, fl in enumerate(yuzler):
        for f_ in fl:
            if f_ >= ni:
                hata["yuz_ic_degil"] += 1
            elif {int(own[f_]), int(nei[f_])} != {int(cb[i]), int(cc[i])}:
                hata["yuz_cifti_uyusmuyor"] += 1
    ok = (V[cb] > 0) & (V[cc] > 0) & (A > 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        q = np.where(ok, V[cc] / V[cb], np.nan)
        R = np.where(ok, np.maximum(q, 1 / q), np.nan)
        lp = np.where(ok, V[cc] / A, np.nan)
        te = np.where(ok, V[cb] / A, np.nan)
    qk = np.array([float(r["q"]) for r in rows])
    Ak = np.array([float(r["A_kap"]) for r in rows])
    with np.errstate(invalid="ignore", divide="ignore"):
        fark_q = np.nanmax(np.abs(q / qk - 1)) if n else 0.0
        fark_A = np.nanmax(np.abs(A / Ak - 1)) if n else 0.0
    kap = tur == "kap"
    dar = np.array([r["dar"] == "1" for r in rows])
    kenar = np.array([int(r.get("dugum_kap_sayisi", 1)) > 1 for r in rows])
    tohum = np.array([int(r.get("tohum_katmani", 0)) > 0 for r in rows])
    yama = np.array([r["yama"] for r in rows])
    grp = {"kap": kap, "yan": ~kap, "kap_duz": kap & ~kenar, "kap_kenar": kap & kenar, "kap_dar": kap & dar,
           "kap_genis": kap & ~dar}
    for y in sorted(set(yama[kap])):
        grp["kap_yama:" + y] = kap & (yama == y)
    if tohum.any():
        grp["kap_tohumlu"] = kap & tohum
        grp["kap_tohumsuz"] = kap & ~tohum
    if bolge:
        C = np.array([[float(r["cx"]), float(r["cy"]), float(r["cz"])] for r in rows])
        ib = bolge_icinde(bolge, C * olcek)
        grp["kap_bolge"] = kap & ib
        grp["kap_bolge_disi"] = kap & ~ib
    out = {"kayit": csv_yolu, "satir": n, "kap": int(kap.sum()), "yan": int((~kap).sum()),
           "gecersiz_hacim_veya_alan": int(np.count_nonzero(~ok)), "hata": hata,
           "kayitla_en_buyuk_bagil_fark": {"q": float(fark_q), "A_kap": float(fark_A)}, "kapsamlar": {}}
    for g, sel in grp.items():
        if not sel.any():
            continue
        out["kapsamlar"][g] = {"n": int(sel.sum()), "gecersiz": int(np.count_nonzero(sel & ~ok)), "q": _dag(q[sel]),
                               "R": _dag(R[sel]), "l_poly": _dag(lp[sel]), "t_BL_es": _dag(te[sel])}
    if sutun is not None:
        sk = son_katman(m, sutun)
        arac = set(int(x) for x in sk["yuz"])
        uretim = set(f_ for i, fl in enumerate(yuzler) if kap[i] for f_ in fl)
        out["tanima_karsilastirma"] = {"arac_kapak_yuzu": len(arac), "uretim_kapak_yuzu": len(uretim),
                                       "ortak": len(arac & uretim), "yalniz_arac": len(arac - uretim),
                                       "yalniz_uretim": len(uretim - arac), "arac_yan_temas": sk["yan_temas"],
                                       "not": "araç sütun başına tek üst kapak yüzü tanır; üretimde PLANAR aşamasının "
                                              "böldüğü kapaklar birden çok yüzdür (parçalar 'yalniz_uretim' ve aracın "
                                              "'yan temas' sayısında görünür)"}
    return out


def uretim_markdown(u):
    f = pd._f
    L = [f"\n## BL kap -> çekirdek: üretim kaydının bağımsız yeniden ölçümü (`{u['kayit']}`)\n",
         f"{u['satir']} satır: kap {u['kap']}, yan temas {u['yan']}; geçersiz (V <= 0 veya A = 0) "
         f"{u['gecersiz_hacim_veya_alan']}; yüz / hücre çifti tutarsızlığı {u['hata']}; kayıttaki değerle en büyük bağıl "
         f"fark q {u['kayitla_en_buyuk_bagil_fark']['q']:.2e}, A_kap {u['kayitla_en_buyuk_bagil_fark']['A_kap']:.2e}.\n",
         "| kapsam | n | q P50 | P90 | P95 | P99 | max | q>3 | q>5 | R P50 | R P99 | l_poly P50 | t_BL_es P50 |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for g, e in u["kapsamlar"].items():
        q, R = e["q"], e["R"]
        L.append(f"| {g} | {e['n']} | {f(q.get('p50'))} | {f(q.get('p90'))} | {f(q.get('p95'))} | {f(q.get('p99'))} | "
                 f"{f(q.get('max'))} | {q.get('ust_3')} | {q.get('ust_5')} | {f(R.get('p50'))} | {f(R.get('p99'))} | "
                 f"{f(e['l_poly'].get('p50'))} | {f(e['t_BL_es'].get('p50'))} |")
    if "tanima_karsilastirma" in u:
        L.append(f"\nKapak tanıma karşılaştırması: {u['tanima_karsilastirma']}")
    return "\n".join(L) + "\n"


def main(argv=None):
    import argparse
    import json
    import os
    ap = argparse.ArgumentParser(description="BL kap -> çekirdek arayüzü: üretim kaydının (kap_arayuz.csv) bağımsız "
                                             "yeniden ölçümü ve aracın kendi tanımasıyla arayüz ölçümü")
    ap.add_argument("vaka", help="OpenFOAM vaka dizini")
    ap.add_argument("--kayit", help="kap_arayuz.csv (varsayılan: <vaka>/kap_arayuz.csv)")
    ap.add_argument("--bolge", help="kutu:... | silindir:... (mesh biriminde)")
    ap.add_argument("--bl-derinlik", type=int, default=12)
    ap.add_argument("--tanima", action="store_true", help="aracın kendi sütun tanımasıyla da ölç ve karşılaştır")
    ap.add_argument("--json")
    ap.add_argument("--md")
    a = ap.parse_args(argv)
    m, kim = pd.vaka_oku(a.vaka)
    yg = pd.YuzGeometrisi(m)
    hm = pd.HucreOlculeri(m, yg)
    V = hm.hacim_yelpaze
    bolge = bolge_coz(a.bolge)
    sutun = None
    out = {}
    if a.tanima:
        _, _, _, _, sutun = pd.bl_yuzleri(m, a.bl_derinlik)
        out["arac"] = analiz(m, yg, hm, V, sutun, bolge)
    kayit = a.kayit or os.path.join(a.vaka, "kap_arayuz.csv")
    if os.path.exists(kayit):
        olcek = 1.0
        kj = os.path.join(os.path.dirname(os.path.abspath(kayit)), "polyMesher_kayit.json")
        if os.path.exists(kj):
            olcek = float(json.load(open(kj)).get("birim", {}).get("olcek", 1.0))
        out["uretim"] = uretim_kaydi(m, yg, V, kayit, bolge, sutun, olcek)
    text = ""
    if "uretim" in out:
        text += uretim_markdown(out["uretim"])
    if "arac" in out:
        text += markdown(out["arac"])
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1, ensure_ascii=False, default=float)
    if a.md:
        open(a.md, "w").write(text)
    print(text)
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
