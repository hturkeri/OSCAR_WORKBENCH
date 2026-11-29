#!/usr/bin/env python3
"""docs/yuzey_temel/<ad>/{olcum,kayit}.json dosyalarından Markdown tabloları ve özet JSON üretir.

  python3 tools/yuzey_tablo.py c18 c40 [--cikti docs/yuzey_temel/tablolar.md]

Yalnız olcum.json'da bulunan sayıları aktarır; hesaplanmamış bir değer '-' olarak yazılır (uydurma yok)."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.environ.get("YUZEY_DOCS", os.path.join(ROOT, "docs", "yuzey_temel"))
BOLGELER = ["kanal", "donus", "dik_duz", "genis_oda"]
YUZEYLER = [("i_ucgen", "(i) yüzey üçgenleri"), ("ii_kapak", "(ii) BL kapağı"), ("iii_poly", "(iii) duvar çokgenleri")]


def g(d, *yol):
    for k in yol:
        if d is None or not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def f(x, n=3):
    if x is None:
        return "-"
    if isinstance(x, int):
        return str(x)
    if abs(x) >= 1000:
        return f"{x:.0f}"
    return f"{x:.{n}g}"


def satirlar(ad, ol, kay):
    """ad: durum adı; satır listesi (yüzey, bölge, ölçü...)."""
    out = []
    for yk, ya in YUZEYLER:
        Y = g(ol, "yuzeyler", yk)
        if not Y:
            continue
        for b in BOLGELER:
            r = g(Y, "bolgeler", b)
            if not r or not r.get("yuz"):
                continue
            ucg = r.get("ucgen")
            cok = r.get("cokgen", {})
            ks = g(cok, "kenar_sayisi", "dagilim") or {}
            n_top = sum(ks.values()) or 1
            ar = r.get("aralik", {})
            out.append(dict(
                durum=ad, yuzey=yk, bolge=b, yuz=r["yuz"], kenar=r.get("kenar"),
                kenar_med=g(r, "kenar_uzunlugu", "medyan"), kenar_p90=g(r, "kenar_uzunlugu", "p90"),
                kenar_max=g(r, "kenar_uzunlugu", "maks"),
                alan_med=g(r, "alan", "medyan"), alan_p90=g(r, "alan", "p90"), alan_max=g(r, "alan", "maks"),
                q_min=g(ucg, "kalite_q", "min"), q_p5=g(ucg, "kalite_q", "p5"), q_med=g(ucg, "kalite_q", "medyan"),
                aci_min=g(ucg, "min_aci", "min"), aci_p5=g(ucg, "min_aci", "p5"),
                kenar_orani_p95=g(ucg, "kenar_orani", "p95"), kenar_orani_max=g(ucg, "kenar_orani", "maks"),
                val_ic=g(ucg, "ic_dugum_valansi", "adet"), val_6=g(ucg, "ic_dugum_valansi", "6_orani"),
                val_5_7=g(ucg, "ic_dugum_valansi", "5_7_orani"),
                n_edge_ort=g(cok, "kenar_sayisi", "ortalama"),
                n_edge_567=(ks.get("5", 0) + ks.get("6", 0) + ks.get("7", 0)) / n_top if ks else None,
                uzama_med=g(cok, "uzama", "medyan"), uzama_p95=g(cok, "uzama", "p95"), uzama_max=g(cok, "uzama", "maks"),
                kisa_p5=g(cok, "kisa_kenar_orani", "p5"), kisa_min=g(cok, "kisa_kenar_orani", "min"),
                ters_kose=g(cok, "ters_kose_sayisi"),
                duzluk_min=g(cok, "duzluk", "min"), warp_p95=g(cok, "carpiklik_aci", "p95"), warp_max=g(cok, "carpiklik_aci", "maks"),
                rL_med=g(r, "komsu", "uzunluk_orani", "medyan"), rL_p95=g(r, "komsu", "uzunluk_orani", "p95"),
                rL_max=g(r, "komsu", "uzunluk_orani", "maks"),
                rL_yuzici_p95=g(r, "komsu", "yuz_ici", "uzunluk_orani", "p95"),
                nacisi_p95=g(r, "komsu", "normal_acisi", "p95"), nacisi_max=g(r, "komsu", "normal_acisi", "maks"),
                cad_merkez_p95_h=g(r, "cad_sapmasi", "merkez_uzaklik_bolu_h", "p95"),
                cad_merkez_max=g(r, "cad_sapmasi", "merkez_uzaklik", "maks"),
                cad_kose_max=g(r, "cad_sapmasi", "kose_uzaklik", "maks"),
                egri_gecen=g(r, "cad_sapmasi", "egri_gecen_cokgen"),
                h_med=g(r, "yerel_boyut_h", "medyan"), h_p90=g(r, "yerel_boyut_h", "p90"),
                hegr_oran_med=g(r, "egrilik_ihtiyaci", "h_bolu_h_egr", "medyan"),
                hegr_oran_p90=g(r, "egrilik_ihtiyaci", "h_bolu_h_egr", "p90"),
                hegr_gt125=g(r, "egrilik_ihtiyaci", "h_gt_1_25_h_egr_orani"),
                D_adet=g(ar, "D", "adet"), D_min=g(ar, "D", "min"), D_med=g(ar, "D", "medyan"),
                DH_min=g(ar, "D_bolu_h", "min"), DH_p10=g(ar, "D_bolu_h", "p10"), DH_med=g(ar, "D_bolu_h", "medyan"),
                DH_lt3=None,
                hw_med=g(ar, "hucre_yuruyusu", "hucre_sayisi", "medyan"), hw_min=g(ar, "hucre_yuruyusu", "hucre_sayisi", "min"),
                ozellik_kenari=g(r, "ozellik", "ozellik_kenari"),
                kapak_duvar=g(r, "ozellik_kapak_duvar"),
            ))
    return out


def tablo(basliklar, satirlist):
    s = "| " + " | ".join(basliklar) + " |\n|" + "|".join(["---"] * len(basliklar)) + "|\n"
    for r in satirlist:
        s += "| " + " | ".join(r) + " |\n"
    return s


def main():
    adlar = [a for a in sys.argv[1:] if not a.startswith("--")]
    cikti = os.path.join(DOCS, "tablolar.md")
    if "--cikti" in sys.argv:
        cikti = sys.argv[sys.argv.index("--cikti") + 1]
        adlar = [a for a in adlar if a != cikti]
    kayit, hepsi = {}, []
    for ad in adlar:
        ol = json.load(open(os.path.join(DOCS, ad, "olcum.json")))
        ka = json.load(open(os.path.join(DOCS, ad, "kayit.json")))
        kayit[ad] = ka
        hepsi += satirlar(ad, ol, ka)
    md = "# Yüzey taban çizgisi tabloları (otomatik üretildi: tools/yuzey_tablo.py)\n\n"
    md += "Uzunluk birimi mm (CAD birimi). Bütün sayılar `olcum.json` / `kayit.json` dosyalarından aynen alınmıştır.\n\n"
    md += "## Koşu kaydı\n\n"
    md += tablo(["durum", "değişiklik", "yüzey üçgeni", "hücre", "tam koşu [s]", "yüzey koşusu [s]", "sonuç", "ikili sha256 (ilk 12)"],
                [[a, json.dumps(k["degisiklik"]), f(g(k, "tam_kosu", "ucgen")), f(g(k, "tam_kosu", "hucre")),
                  f(g(k, "tam_kosu", "sure_s")), f(g(k, "yuzey_kosusu", "sure_s")), str(g(k, "tam_kosu", "sonuc")),
                  k["backend"]["ikili_sha256"][:12]] for a, k in kayit.items()])
    md += "\n## Özet karşılaştırma (her durum için kanal / dönüş; ayrıntılı tablolar aşağıda)\n\n"
    for b in ("kanal", "donus"):
        md += f"\n### bölge `{b}`: (i) üçgenler ve (iii) çokgenler\n\n"
        satir = []
        for ad in adlar:
            ri = [r for r in hepsi if r["durum"] == ad and r["yuzey"] == "i_ucgen" and r["bolge"] == b]
            rp = [r for r in hepsi if r["durum"] == ad and r["yuzey"] == "iii_poly" and r["bolge"] == b]
            ri, rp = (ri[0] if ri else {}), (rp[0] if rp else {})
            k = kayit[ad]
            satir.append([ad, f(g(k, "yuzey_kosusu", "ucgen")), f(g(k, "tam_kosu", "hucre")),
                          f(ri.get("yuz")), f(ri.get("h_med")), f(ri.get("q_p5")), f(ri.get("aci_p5")), f(ri.get("rL_p95")),
                          f(ri.get("DH_p10")), f(ri.get("DH_min")), f(rp.get("yuz")), f(rp.get("uzama_p95")), f(rp.get("kisa_p5")),
                          f(rp.get("n_edge_567")), f(rp.get("rL_p95"))])
        md += tablo(["durum", "yüzey üçgeni (tüm)", "hücre (tüm)", "(i) üçgen", "h med [mm]", "q p5", "min açı p5 [°]", "r_L p95",
                     "D/h p10", "D/h min", "(iii) çokgen", "uzama p95", "kısa kenar p5", "kenar 5-6-7 payı", "çokgen r_L p95"], satir)
    for yk, ya in YUZEYLER:
        for b in BOLGELER:
            rows = [r for r in hepsi if r["yuzey"] == yk and r["bolge"] == b]
            if not rows:
                continue
            md += f"\n## {ya} - bölge `{b}`\n\n"
            if yk != "iii_poly":
                md += "Üçgen ölçüleri:\n\n"
                md += tablo(["durum", "yüz", "kenar", "kenar med/p90/maks", "alan med/p90/maks", "q min/p5/med", "min açı min/p5",
                             "kenar oranı p95/maks", "iç düğüm / valans 6 / 5-7"],
                            [[r["durum"], f(r["yuz"]), f(r["kenar"]), "/".join(f(r[k]) for k in ("kenar_med", "kenar_p90", "kenar_max")),
                              "/".join(f(r[k]) for k in ("alan_med", "alan_p90", "alan_max")),
                              "/".join(f(r[k]) for k in ("q_min", "q_p5", "q_med")), "/".join(f(r[k]) for k in ("aci_min", "aci_p5")),
                              "/".join(f(r[k]) for k in ("kenar_orani_p95", "kenar_orani_max")),
                              "/".join(f(r[k]) for k in ("val_ic", "val_6", "val_5_7"))] for r in rows])
            else:
                md += "Çokgen ölçüleri:\n\n"
                md += tablo(["durum", "çokgen", "kenar sayısı ort / %5-6-7", "uzama med/p95/maks", "kısa kenar oranı p5/min",
                             "ters köşe (0/1/2+)", "düzlük min", "warp açısı p95/maks [°]"],
                            [[r["durum"], f(r["yuz"]), f(r["n_edge_ort"]) + " / " + f(r["n_edge_567"]),
                              "/".join(f(r[k]) for k in ("uzama_med", "uzama_p95", "uzama_max")),
                              "/".join(f(r[k]) for k in ("kisa_p5", "kisa_min")),
                              "/".join(str(r["ters_kose"].get(k, "-")) for k in ("0", "1", "2+")) if r["ters_kose"] else "-",
                              f(r["duzluk_min"]), "/".join(f(r[k]) for k in ("warp_p95", "warp_max"))] for r in rows])
                md += "\nKenar uzunluğu / alan:\n\n"
                md += tablo(["durum", "kenar med/p90/maks", "alan med/p90/maks"],
                            [[r["durum"], "/".join(f(r[k]) for k in ("kenar_med", "kenar_p90", "kenar_max")),
                              "/".join(f(r[k]) for k in ("alan_med", "alan_p90", "alan_max"))] for r in rows])
            md += "\nKomşu geçişi, normal değişimi, CAD, eğrilik ihtiyacı:\n\n"
            md += tablo(["durum", "uzunluk oranı r_L med/p95/maks", "r_L yüz içi p95", "normal açısı p95/maks [°]",
                         "CAD merkez sapması/h p95; maks [mm]", "CAD köşe maks [mm]", "eğri geçen çokgen", "h/h_eğri med/p90; >1.25 oranı"],
                        [[r["durum"], "/".join(f(r[k]) for k in ("rL_med", "rL_p95", "rL_max")), f(r["rL_yuzici_p95"]),
                          "/".join(f(r[k]) for k in ("nacisi_p95", "nacisi_max")),
                          f(r["cad_merkez_p95_h"]) + "; " + f(r["cad_merkez_max"]), f(r["cad_kose_max"]), f(r["egri_gecen"]),
                          "/".join(f(r[k]) for k in ("hegr_oran_med", "hegr_oran_p90")) + "; " + f(r["hegr_gt125"])] for r in rows])
            md += "\nKarşı duvar aralığı D (ışın, akışkan tarafı) ve D / yerel boyut:\n\n"
            md += tablo(["durum", "D bulunan", "D min/med [mm]", "D/h min/p10/med", "poly hücre yürüyüşü min/med"],
                        [[r["durum"], f(r["D_adet"]), "/".join(f(r[k]) for k in ("D_min", "D_med")),
                          "/".join(f(r[k]) for k in ("DH_min", "DH_p10", "DH_med")),
                          "/".join(f(r[k]) for k in ("hw_min", "hw_med"))] for r in rows])
            if yk == "ii_kapak":
                md += "\nKapak ile duvar seviyesinde özellik kenarı kararı (aynı üçgen bağlantısı):\n\n"
                md += tablo(["durum", "kenar", "ikisinde de", "yalnız duvarda", "yalnız kapakta", "yalnız açı ile (duvar/kapak)"],
                            [[r["durum"]] + ([f(r["kapak_duvar"].get(k)) for k in ("kenar", "ikisinde_de_ozellik", "yalniz_duvarda", "yalniz_kapakta")] +
                                             [f(r["kapak_duvar"].get("yalniz_aci_ile_ozellik_duvar")) + "/" + f(r["kapak_duvar"].get("yalniz_aci_ile_ozellik_kapak"))]
                                             if r["kapak_duvar"] else ["-"] * 5) for r in rows])
    open(cikti, "w").write(md)
    json.dump({"kayit": kayit, "satirlar": hepsi}, open(os.path.join(DOCS, "ozet.json"), "w"), indent=1)
    print(cikti, len(hepsi), "satir")


if __name__ == "__main__":
    main()
