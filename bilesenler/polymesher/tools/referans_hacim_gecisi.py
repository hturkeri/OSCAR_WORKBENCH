#!/usr/bin/env python3
"""Sahibin referans Fluent poly mesh'i (.msh.h5) üzerinde bağımsız hacim / komşu hacim oranı yeniden üretimi.

Kullanım:
    python3 tools/referans_hacim_gecisi.py <dosya.msh.h5> [--md out.md] [--json out.json]

Okuma (h5py, yalnız bu araçta): düğümler, yüz düğüm listeleri, c0/c1, yüz bölgeleri.  Yön kuralı AÇIKÇA
uygulanır: bu dosyada yüzün sağ el normali c0'A DOĞRU bakar; bu yüzden her yüzün düğüm sırası ters çevrilir
(ilk düğüm korunur) ve normal c0'dan (sahip) dışa bakar.  Yalnız c1'i olan yüz (c0 = 0) varsa sahip c1 olur ve
yüz ters çevrilmez (normal c0 tarafına = c1'in dışına bakıyordur).  Mutlak değer kullanılmaz: yanlış işaret
negatif hacim olarak görünür.  Hücre / yüz kimlikleri dosyanınkiyle (1 tabanlı) raporlanır.

Hacim:  V_c = 1/3 sum_f s_cf A_f.(c_f - r_c)   (poly_denetim.HucreOlculeri.hacim_yelpaze; c_f işaretli
ağırlıklı yüz merkezi; r_c yüz merkezlerinin ortalaması) ve aynı formül c_f yerine köşe ortalaması c0 ile.
Komşu oranı: poly_denetim.hacim_gecisi (iç yüzler, her yüz bir kez).  Yüzdelikler: numpy.percentile
varsayılan 'linear' kuralı (medyan = numpy.median).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import poly_denetim as pd  # noqa: E402
from pmgui.meshio_poly import PolyMesh, Patch, file_sha256, _reverse_faces  # noqa: E402

# sahibin bildirdiği ölçümler (2026-11-20 koordinatör mesajı); kabul eşiği DEĞİL, tek bir mesh'in ölçümü
SAHIP = {
    "hucre": 231300, "yuz": 1216458, "ic_yuz": 1178038,
    "toplam_hacim": 1056145.6028184376, "min_hacim": 0.00005508443137323551, "max_hacim": 211.17798929065748,
    "R_medyan": 1.3569683579351732, "R_ortalama": 1.6209672691509651, "R_p90": 2.4039311077768186,
    "R_p95": 2.9164924842125846, "R_p99": 4.738320740739288, "R_p99_9": 12.313257817029154,
    "R_max": 160.57502290755113,
    "R>1.728": 315710, "R>3": 52604, "R>5": 10570, "R>10": 2396, "R>20": 385, "R>50": 60,
    "SC_medyan": 2.3102544312287296, "SC_p99": 10.90797483584676, "SC_max": 160.57502290755113,
    "enbuyuk_R_yuz": 433436, "enbuyuk_R_hucre_a": 60164, "enbuyuk_R_V_a": 0.0004902736895097871,
    "enbuyuk_R_hucre_b": 86331, "enbuyuk_R_V_b": 0.07872570892400367,
    "hacim_bagil_fark_320": 1.7624343082749168e-13, "kapanma_hatasi_320": 1.5649326303460725e-16,
}
SAHIP_SHA = "ec1ed052774de33c928d9624903837c5376409bcf928f23baec28cd0ff2ef58c"
FLUENT_TUR = {2: "interior", 3: "wall", 4: "patch", 5: "patch", 7: "symmetry", 10: "patch", 20: "patch",
              36: "patch", 37: "patch", 12: "cyclic", 8: "cyclic", 24: "interface", 31: "patch"}


def oku(path):
    """Ham okuma; yön kuralı açık.  (mesh, bilgi)"""
    import h5py
    with h5py.File(path, "r") as h:
        m = h["meshes/1"]
        nc = int(m.attrs["cellCount"][0])
        nf = int(m.attrs["faceCount"][0])
        nn = int(m.attrs["nodeCount"][0])
        units = m.attrs["units"]
        units = units.decode() if isinstance(units, bytes) else str(units)
        xyz = np.full((nn, 3), np.nan)
        for g in m["nodes/coords"].values():
            xyz[int(g.attrs["minId"][0]) - 1:int(g.attrs["maxId"][0])] = g[:]
        c0 = np.zeros(nf, np.int64)
        c1 = np.zeros(nf, np.int64)
        cnt = np.zeros(nf, np.int64)
        blocks = []
        for key in sorted(m["faces/nodes"], key=int):
            g = m["faces/nodes/" + key]
            a, b = int(g.attrs["minId"][0]) - 1, int(g.attrs["maxId"][0])
            cnt[a:b] = g["nnodes"][:]
            blocks.append((a, g["nodes"][:].astype(np.int64) - 1))
            c0[a:b] = m["faces/c0/" + key][:]
            c1[a:b] = m["faces/c1/" + key][:]
        blocks.sort(key=lambda t: t[0])
        nodes = np.concatenate([b for _, b in blocks])
        z = m["faces/zoneTopology"]
        names = z["name"][0]
        names = (names.decode() if isinstance(names, bytes) else str(names)).split(";")
        zones = [dict(name=nm, first=int(z["minId"][i]) - 1, last=int(z["maxId"][i]), type=int(z["zoneType"][i]))
                 for i, nm in enumerate(names)]
    offs = np.zeros(nf + 1, np.int64)
    np.cumsum(cnt, out=offs[1:])
    only1 = (c0 == 0) & (c1 > 0)
    flip = ~only1                                     # normal c0'a doğru -> ters çevir (sahip = c0)
    nodes = _reverse_faces(offs, nodes, flip)
    own = np.where(only1, c1, c0)
    nei = np.where(only1, 0, c1)
    internal = (own > 0) & (nei > 0)
    zone_of = np.full(nf, -1, np.int64)
    for k, zz in enumerate(zones):
        zone_of[zz["first"]:zz["last"]] = k
    bnd = np.flatnonzero(~internal)
    bnd = bnd[np.argsort(zone_of[bnd], kind="stable")]
    order = np.concatenate([np.flatnonzero(internal), bnd])
    sizes = cnt[order]
    noffs = np.zeros(nf + 1, np.int64)
    np.cumsum(sizes, out=noffs[1:])
    gather = np.repeat(offs[order] - noffs[:-1], sizes) + np.arange(int(noffs[-1]))
    ni = int(internal.sum())
    patches, start = [], ni
    bz = zone_of[bnd]
    for k, zz in enumerate(zones):
        c = int((bz == k).sum())
        if c:
            patches.append(Patch(zz["name"], FLUENT_TUR.get(zz["type"], "patch"), start, c))
            start += c
    mesh = PolyMesh(xyz, noffs, nodes[gather], own[order] - 1, nei[order][:ni] - 1, patches, nc,
                    source=os.path.abspath(path), length_unit=units, native_face_ids=order + 1,
                    native_cell_ids=np.arange(1, nc + 1))
    info = {"birim": units, "yalniz_c1_yuz": int(only1.sum()), "ters_cevrilen_yuz": int(flip.sum()),
            "c0_buyuk_c1_ic_yuz": int(np.count_nonzero(internal & (c0 > c1))),
            "yon_kurali": "H5'te sağ el normali c0'a doğru; her yüz ters çevrildi (ilk düğüm korunur), normal "
                          "sahip c0'dan dışa"}
    return mesh, info


def _rel(a, b):
    if a is None or b is None:
        return None
    return float(a / b - 1.0) if b != 0 else (0.0 if a == 0 else float("inf"))


def calistir(path):
    t0 = time.time()
    sha = file_sha256(path)
    m, info = oku(path)
    t_oku = time.time() - t0
    yg = pd.YuzGeometrisi(m)
    hm = pd.HucreOlculeri(m, yg)
    ni = m.n_internal
    V = hm.hacim_yelpaze
    hg = pd.hacim_gecisi(m.owner[:ni], m.neighbour, V, m.n_cells, eps=1e-12)
    R, SC = hg["R"], np.where(hg["komsu_yok"], np.nan, hg["SC"])
    Rf = R[np.isfinite(R)]
    q = lambda v, p: float(np.percentile(v, p))  # noqa: E731
    biz = {
        "hucre": m.n_cells, "yuz": m.n_faces, "ic_yuz": ni,
        "toplam_hacim": float(V.sum()), "min_hacim": float(V.min()), "max_hacim": float(V.max()),
        "R_medyan": float(np.median(Rf)), "R_ortalama": float(Rf.mean()), "R_p90": q(Rf, 90), "R_p95": q(Rf, 95),
        "R_p99": q(Rf, 99), "R_p99_9": q(Rf, 99.9), "R_max": float(Rf.max()),
    }
    for x in (1.728, 3, 5, 10, 20, 50):
        biz[f"R>{x:g}"] = int(np.count_nonzero(Rf > x))
    SCf = SC[np.isfinite(SC)]
    biz.update({"SC_medyan": float(np.median(SCf)), "SC_p99": q(SCf, 99), "SC_max": float(SCf.max())})
    f = int(np.nanargmax(R))
    a, b = int(m.owner[f]), int(m.neighbour[f])
    biz.update({"enbuyuk_R_yuz": int(m.native_face_ids[f]), "enbuyuk_R_hucre_a": a + 1, "enbuyuk_R_V_a": float(V[a]),
                "enbuyuk_R_hucre_b": b + 1, "enbuyuk_R_V_b": float(V[b])})
    if biz["enbuyuk_R_V_a"] > biz["enbuyuk_R_V_b"]:   # sahibin sırası: küçük hacimli hücre önce
        biz["enbuyuk_R_hucre_a"], biz["enbuyuk_R_hucre_b"] = biz["enbuyuk_R_hucre_b"], biz["enbuyuk_R_hucre_a"]
        biz["enbuyuk_R_V_a"], biz["enbuyuk_R_V_b"] = biz["enbuyuk_R_V_b"], biz["enbuyuk_R_V_a"]
    biz["hacim_bagil_fark_320"] = float(np.max(np.abs(hm.hacim - V) / np.abs(V)))
    biz["kapanma_hatasi_320"] = float(np.nanmax(hm.kapalilik))
    # ek denetimler
    ek = {"pozitif_sonlu_hacim": bool(np.all(np.isfinite(V)) and np.all(V > 0)),
          "pozitif_olmayan_hacim": int(np.count_nonzero(~(V > 0))),
          "diverjans_hacmi_toplam": float(hm.hacim.sum()),
          "diverjans_yelpaze_max_bagil_fark": float(np.max(np.abs(hm.hacim - V) / np.abs(V))),
          "negatif_yuz_piramidi_yuz_tarafi": hm.neg_piramit_yuz,
          "komsu_yok": int(hg["komsu_yok"].sum()),
          "tanimsiz_R": int(np.count_nonzero(~np.isfinite(R))),
          "hacim_tanim_farki_dagilim": pd.dagilim(hm.hacim_tanim_farki),
          "kapanma_dagilim": pd.dagilim(hm.kapalilik)}
    # yüzdelik kuralı: başka numpy yöntemleri ne verirdi
    yontem = {}
    for meth in ("linear", "lower", "higher", "nearest", "midpoint", "hazen", "weibull", "median_unbiased"):
        yontem[meth] = {f"p{p}": float(np.percentile(Rf, p, method=meth)) for p in (90, 95, 99, 99.9)}
    # kendi topolojik BL / çekirdek sınıflandırmamız
    t = time.time()
    side, cap, blc, bloz, _ = pd.bl_yuzleri(m, 12)
    bm = np.zeros(m.n_cells, bool)
    bm[blc] = True
    tip = bm[m.owner[:ni]].astype(int) + bm[m.neighbour].astype(int)
    bolum = {}
    for k, sel in (("bl-bl", tip == 2), ("bl-cekirdek", tip == 1), ("cekirdek-cekirdek", tip == 0)):
        r = R[sel]
        r = r[np.isfinite(r)]
        bolum[k] = {"yuz": int(sel.sum()), **({"medyan": float(np.median(r)), "p90": q(r, 90), "p99": q(r, 99),
                                                "p99_9": q(r, 99.9), "max": float(r.max())} if len(r) else {}),
                    **{f">{x:g}": int(np.count_nonzero(r > x)) for x in (1.728, 3, 5, 10, 20, 50)}}
    hb = {}
    for k, ids in (("bl", np.flatnonzero(bm)), ("cekirdek", np.flatnonzero(~bm))):
        s = SC[ids]
        s = s[np.isfinite(s)]
        hb[k] = {"hucre": int(len(ids)), "V_min": float(V[ids].min()) if len(ids) else None,
                 "V_max": float(V[ids].max()) if len(ids) else None,
                 **({"SC_medyan": float(np.median(s)), "SC_p99": q(s, 99), "SC_max": float(s.max())} if len(s) else {})}
    heq = pd.esdeger_tet_kenari(V)
    out = {"dosya": os.path.abspath(path), "sha256": sha, "sha256_beklenen": SAHIP_SHA, "sha_eslesti": sha == SAHIP_SHA,
           "okuma": info, "sahip": SAHIP, "biz": biz,
           "bagil_fark": {k: _rel(biz.get(k), v) if isinstance(v, float) else (biz.get(k) - v if biz.get(k) is not None
                                                                               else None) for k, v in SAHIP.items()},
           "ek": ek, "yuzdelik_yontemleri_R": yontem, "bl_siniflandirmasi_bizim": {"oz": bloz, "yuz_ciftleri": bolum,
                                                                                 "hucreler": hb},
           "h_esdeger": pd.dagilim(heq), "SC_kup_koku_max": float(np.cbrt(SCf.max())),
           "sure_s": {"okuma": t_oku, "toplam": time.time() - t0, "bl": time.time() - t}}
    return out


def markdown(o):
    s, b, d = o["sahip"], o["biz"], o["bagil_fark"]
    L = ["# Referans mesh üzerinde hacim / komşu hacim oranı yeniden üretimi\n",
         f"Dosya: `{o['dosya']}`  \nSHA-256: `{o['sha256']}` ({'beklenenle aynı' if o['sha_eslesti'] else '**BEKLENENDEN FARKLI**'}); "
         f"birim {o['okuma']['birim']}.\n",
         "> Bu sayılar TEK bir mesh'in (sahibin Fluent poly BL3 swirler mesh'i) ölçümleridir; bizim mesh'lerimiz için "
         "kabul eşiği DEĞİLDİR.\n",
         f"Okuma: tools/referans_hacim_gecisi.py (h5py ile ham okuma; kalite sayıları okunmaz).  Yön: "
         f"{o['okuma']['yon_kurali']}; ters çevrilen yüz {o['okuma']['ters_cevrilen_yuz']}, yalnız c1'li yüz "
         f"{o['okuma']['yalniz_c1_yuz']}; c0 > c1 olan iç yüz {o['okuma']['c0_buyuk_c1_ic_yuz']} (sahip = c0 olarak "
         "bırakıldı; hacim hesabını etkilemez).  Mutlak değer kullanılmadı: bütün hacimler işaretli.\n",
         "Hacim: V_c = 1/3 sum_f s_cf A_f.(c_f - r_c); A_f = 0.5 sum (p_i - c0) x (p_(i+1) - c0); c_f işaretli "
         "yelpaze alanlarıyla ağırlıklı merkez; r_c = hücrenin yüz merkezlerinin ortalaması; s_cf = +1 sahip, -1 "
         "komşu.  R yüz başına (her iç yüz bir kez), SC hücre başına: İKİ AYRI dağılım.  Yüzdelik kuralı: "
         "numpy.percentile varsayılan 'linear' (medyan = numpy.median, çift sayıda değerde iki orta değerin "
         "ortalaması).\n",
         "## Yan yana\n", "| büyüklük | sahip | bizim | bağıl fark (bizim/sahip - 1) veya fark |", "|---|---|---|---|"]
    ad = {"hacim_bagil_fark_320": "aynı hacim tanımının iki bağımsız hesabı arası en büyük bağıl fark (sahip: 320 "
                                  "hücre; biz: TÜM hücreler, r = küresel kutu merkezi vs r_c = hücre yüz merkezleri "
                                  "ortalaması)",
          "kapanma_hatasi_320": "alan vektörü kapanma hatası |sum s A|/sum|A| (sahip: 320 hücre; biz: TÜM hücreler)"}
    for k, v in s.items():
        bv = b.get(k)
        dd = d.get(k)
        fmt = (lambda x: f"{x:.17g}") if isinstance(v, float) else str
        L.append(f"| {ad.get(k, k)} | {fmt(v)} | {fmt(bv) if bv is not None else '-'} | "
                 f"{(f'{dd:.3e}' if isinstance(dd, float) else dd) if dd is not None else '-'} |")
    e = o["ek"]
    L += ["\n## Ek denetimler\n",
          f"- Bütün hacimler pozitif ve sonlu: {'evet' if e['pozitif_sonlu_hacim'] else 'HAYIR'} "
          f"(pozitif olmayan {e['pozitif_olmayan_hacim']}).",
          f"- Diverjans hacmi (küresel referans) toplamı {e['diverjans_hacmi_toplam']:.17g}; hücre başına diverjans / "
          f"yelpaze en büyük bağıl farkı {e['diverjans_yelpaze_max_bagil_fark']:.3e}.",
          f"- İki yüz merkezi tanımıyla hacim farkı dağılımı (tüm hücreler): P50 "
          f"{e['hacim_tanim_farki_dagilim'].get('p50', 0):.3e}, P99 {e['hacim_tanim_farki_dagilim'].get('p99', 0):.3e}, "
          f"max {e['hacim_tanim_farki_dagilim'].get('max', 0):.3e}.  Bu, iki FARKLI yüz merkezi tanımının (c_f / köşe "
          "ortalaması c0) hacim farkıdır; yalnız bükülmüş yüzlerden gelir.  Sahibin 320 hücrelik 'iki bağımsız hesap' "
          "farkının karşılığı yan yana tablodaki satırdır (aynı tanım, farklı referans noktası).",
          f"- Negatif yüz piramidi (yüz tarafı): {e['negatif_yuz_piramidi_yuz_tarafi']}; 'komşu yok' hücre: "
          f"{e['komsu_yok']}; tanımsız R: {e['tanimsiz_R']}.",
          f"- max SC^(1/3) = {o['SC_kup_koku_max']:.6g} (eşdeğer hacim tabanlı uzunluk oranı; gerçek kenar oranı "
          f"değil).  h_eq = (6 sqrt2 V)^(1/3): min {o['h_esdeger'].get('min', 0):.4g}, P50 "
          f"{o['h_esdeger'].get('p50', 0):.4g}, max {o['h_esdeger'].get('max', 0):.4g} mm (eşdeğer düzgün tet kenarı; "
          "gerçek kenar değil).",
          "\n## Yüz merkezi ağırlığı (bulgu)\n",
          "İlk denemede yelpaze ağırlığı izdüşüm alanı alpha_i = t_i . n idi; sahibin sayılarından toplam hacimde "
          "-3.4e-9, en küçük hacimde -1.5e-3, R yüzdeliklerinde ~1e-5 bağıl fark ve R > 5 / > 10 sayımlarında 2'şer "
          "fark verdi.  alpha_i = sign(t_i . n) |t_i| (işaretli yelpaze alanı; sahibin tanımı) ile bütün değerler "
          "~1e-14 içinde ve sayımlar birebir tuttu; tools/poly_denetim.py bu tanıma geçirildi.  İki ağırlık düz "
          "yüzlerde aynıdır; fark yalnız bükülmüş yüzlerdedir ve bu mesh'te en küçük hacmi 1.5e-3 bağıl kadar "
          "değiştirecek büyüklüktedir.  |t_i| (işaretsiz, OpenFOAM v1912 faceCentres) toplam hacimde 1.3e-11 bağıl "
          "fark verir, en küçük/en büyük hacim ve uç hücreler sahibinkiyle aynı çıkar.",
          "\n## Yüzdelik kuralı duyarlılığı (yüz başına R)\n", "| yöntem | P90 | P95 | P99 | P99.9 |", "|---|---|---|---|---|"]
    for meth, v in o["yuzdelik_yontemleri_R"].items():
        L.append(f"| {meth} | {v['p90']:.17g} | {v['p95']:.17g} | {v['p99']:.17g} | {v['p99.9']:.17g} |")
    bl = o["bl_siniflandirmasi_bizim"]
    L += ["\n## BL / çekirdek ayrımı (BİZİM topolojik sınıflandırmamız)\n",
          "Dosyada tek poly hücre bölgesi var, BL/çekirdek etiketi yok: yukarıdaki sayılar BÜTÜN iç yüzler içindir.  "
          "Aşağıdaki ayrım bizim sıkı prizma sütun yürüyüşümüzle (tools/bl_olcum.py, duvar yamalarından) yapılan "
          "KENDİ sınıflandırmamızdır; sahibin bir ölçümü değildir.\n",
          f"Tanınan BL hücresi {bl['oz'].get('bl_hucre')}; derinlik histogramı {bl['oz'].get('derinlik_histogrami')}.\n",
          "| yüz çifti | yüz | R medyan | P90 | P99 | P99.9 | max | >1.728 | >3 | >5 | >10 | >20 | >50 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, v in bl["yuz_ciftleri"].items():
        L.append(f"| {k} | {v['yuz']} | " + " | ".join(pd._f(v.get(x)) for x in ("medyan", "p90", "p99", "p99_9", "max"))
                 + " | " + " | ".join(str(v[f'>{x:g}']) for x in (1.728, 3, 5, 10, 20, 50)) + " |")
    L += ["\n| hücre grubu | hücre | V_min | V_max | SC medyan | SC P99 | SC max |", "|---|---|---|---|---|---|---|"]
    for k, v in bl["hucreler"].items():
        L.append(f"| {k} | {v['hucre']} | " + " | ".join(pd._f(v.get(x)) for x in
                                                         ("V_min", "V_max", "SC_medyan", "SC_p99", "SC_max")) + " |")
    L.append(f"\nSüre: okuma {o['sure_s']['okuma']:.1f} s, toplam {o['sure_s']['toplam']:.1f} s.")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("h5")
    ap.add_argument("--md")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    o = calistir(a.h5)
    md = markdown(o)
    if a.md:
        with open(a.md, "w") as f:
            f.write(md)
    else:
        print(md)
    if a.json:
        with open(a.json, "w") as f:
            json.dump(pd._jsonable(o), f, indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
