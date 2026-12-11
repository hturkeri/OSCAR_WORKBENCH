"""Aero / mekanik isterler: şema, doğrulama ve Swirler Designer parametrelerine eşleme.

İsterler dosyası (JSON) kullanıcıya aittir; ajan eksik değeri UYDURMAZ, `rrs isterler-dogrula` çıktısındaki
`eksik` listesini kullanıcıya sorar. Birimler anahtar adındadır (ör. `P3_kPa`).
"""
from __future__ import annotations

import json
from pathlib import Path

from .kaynak import Defter

# anahtar: (birim, zorunlu_mu, açıklama, makul_alt, makul_üst)  — makul aralık yalnız yazım hatası yakalamak içindir
SEMA = {
    "P3_kPa": ("kPa", "hep", "Yanma odası giriş toplam basıncı P3", 50.0, 10000.0),
    "T3_K": ("K", "hep", "Yanma odası giriş sıcaklığı T3", 200.0, 1100.0),
    "dP_P3_max_yuzde": ("%", "hep", "Swirler için izinli en büyük basınç düşümü ΔP/P3", 0.1, 15.0),
    "dP_P3_tasarim_yuzde": ("%", "secimli", "Tasarım noktası ΔP/P3 (yoksa kural OT-02 × en büyük)", 0.1, 15.0),
    "mdot_gs": ("g/s", "hep", "Swirler'dan geçen toplam hava debisi (tek swirler)", 0.1, 1.0e5),
    "mdot_tol_yuzde": ("%", "hep", "Debi toleransı ±", 0.1, 50.0),
    "S_min": ("", "secimli", "Kütle ağırlıklı geometrik swirl sayısı alt sınırı", 0.0, 5.0),
    "S_max": ("", "secimli", "Kütle ağırlıklı geometrik swirl sayısı üst sınırı", 0.0, 5.0),
    "S_hedef": ("", "secimli", "Ön tasarım swirl hedefi (yoksa [S_min, S_max] ortası)", 0.0, 5.0),
    "primer_pay_min_yuzde": ("%", "secimli", "Primer hava payı alt sınırı", 0.0, 100.0),
    "primer_pay_max_yuzde": ("%", "secimli", "Primer hava payı üst sınırı", 0.0, 100.0),
    "primer_pay_hedef_yuzde": ("%", "secimli", "Ön tasarım primer pay hedefi (yoksa aralık ortası)", 0.0, 100.0),
    "D_max_mm": ("mm", "secimli", "Swirler en büyük dış çapı", 5.0, 1000.0),
    "L_max_mm": ("mm", "secimli", "Swirler en büyük eksenel uzunluğu", 2.0, 1000.0),
    "D_t_min_mm": ("mm", "secimli", "Venturi boğazı en küçük çapı (nozul / yakıt filmi)", 0.5, 500.0),
    "donus": ("", "hep", "Primer/sekonder dönüş düzeni: CR (karşı) veya CO (eş)", None, None),
    "imalat": ("", "hep", "İmalat yöntemi: eklemeli veya talasli", None, None),
    "malzeme": ("", "secimli", "Malzeme adı (teknik resim / rapor için)", None, None),
    "on_ayar": ("", "secimli", "Başlangıç geometrisi: Swirler Designer ön ayar adı ya da sıra no (yoksa 0)", None, None),
    "kanat_tipi_p": ("", "secimli", "Primer: flat | curved | slot | hole", None, None),
    "kanat_tipi_s": ("", "secimli", "Sekonder: flat | curved | slot | hole", None, None),
    "N_p": ("", "secimli", "Primer kanat/kanal sayısı", 3, 48),
    "N_s": ("", "secimli", "Sekonder kanat/kanal sayısı", 3, 48),
    "D_liner_mm": ("mm", "cfd", "Can liner iç çapı (tek sektör yanma odası)", 10.0, 2000.0),
    "L_liner_mm": ("mm", "cfd", "Liner uzunluğu (kubbeden çıkışa)", 10.0, 5000.0),
    "D_plenum_mm": ("mm", "cfd", "Swirler önündeki plenum (kubbe) çapı", 10.0, 2000.0),
    "L_plenum_mm": ("mm", "cfd", "Ön plakanın önündeki plenum uzunluğu", 1.0, 2000.0),
    "yakit_tur": ("", "reaktif", "onkarisik (FGM, girişte karışım oranı) | sivi (DPM sprey, simpleSprayFGMFOAM)", None, None),
    "yakit_formul": ("", "reaktif", "Yakıt bileşimi Cantera biçiminde, ör. CH4:1 ya da NC12H26:1", None, None),
    "phi": ("", "reaktif", "Swirler havasına göre eşdeğerlik oranı φ", 0.05, 3.0),
    "mekanizma": ("", "secimli", "Cantera mekanizması (yoksa FoamStudio varsayılanı gri30.yaml)", None, None),
}
SECENEKLER = {"donus": ("CR", "CO"), "imalat": ("eklemeli", "talasli"),
              "kanat_tipi_p": ("flat", "curved", "slot", "hole"), "kanat_tipi_s": ("flat", "curved", "slot", "hole"),
              "yakit_tur": ("onkarisik", "sivi")}
CIFTLER = (("S_min", "S_max"), ("primer_pay_min_yuzde", "primer_pay_max_yuzde"))


def yukle(yol) -> dict:
    veri = json.loads(Path(yol).read_text(encoding="utf-8"))
    return veri.get("isterler", veri)


def dogrula(ist: dict, asama: str = "on_tasarim") -> dict:
    """Döner {"gecerli", "eksik": [...], "hatalar": [...], "uyarilar": [...]}.

    asama: on_tasarim | cfd | reaktif — her aşama kendinden öncekilerin zorunlularını da ister.
    """
    gerek = {"on_tasarim": {"hep"}, "cfd": {"hep", "cfd"}, "reaktif": {"hep", "cfd", "reaktif"}}[asama]
    eksik, hatalar, uyarilar = [], [], []
    for k, (birim, zor, acik, lo, hi) in SEMA.items():
        if k not in ist or ist[k] in (None, ""):
            if zor in gerek:
                eksik.append({"anahtar": k, "birim": birim, "aciklama": acik})
            continue
        v = ist[k]
        if k in SECENEKLER:
            if v not in SECENEKLER[k]:
                hatalar.append(f"{k}={v!r}: izinli değerler {SECENEKLER[k]}")
            continue
        if lo is None:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            hatalar.append(f"{k}: sayı olmalı ({birim})")
            continue
        if not (lo <= v <= hi):
            uyarilar.append(f"{k}={v} {birim}: olağan aralık {lo}–{hi} dışında (birim hatası olabilir)")
    for a, b in CIFTLER:
        if a in ist and b in ist and isinstance(ist[a], (int, float)) and ist[a] > ist[b]:
            hatalar.append(f"{a} > {b}")
    for k in ist:
        if k not in SEMA and not k.startswith("_"):
            uyarilar.append(f"bilinmeyen anahtar: {k}")
    return {"gecerli": not eksik and not hatalar, "eksik": eksik, "hatalar": hatalar, "uyarilar": uyarilar}


def deftere_yaz(ist: dict, defter: Defter) -> None:
    for k, v in ist.items():
        if k in SEMA:
            defter.ekle(f"ister.{k}", v, SEMA[k][0], f"ister:{k}", SEMA[k][2])


def swirler_parametreleri(ist: dict, defter: Defter, ayar) -> dict:
    """İsterlerden Swirler Designer parametreleri (op_*, req_*, cfd_*, yön). Her değer deftere kaynağıyla yazılır.

    `ayar(olcu)` kural veritabanından ayar değeri döndüren işlev (kaynağı deftere yazar).
    """
    out: dict = {}

    def koy(p, v, kaynak, acik=""):
        out[p] = v
        defter.ekle(f"param.{p}", v, "", kaynak, acik)

    koy("op_p3", float(ist["P3_kPa"]), "ister:P3_kPa")
    koy("op_t3", float(ist["T3_K"]), "ister:T3_K")
    if "dP_P3_tasarim_yuzde" in ist:
        koy("op_dp", float(ist["dP_P3_tasarim_yuzde"]), "ister:dP_P3_tasarim_yuzde")
    else:
        oran = ayar("dp_tasarim_orani")
        koy("op_dp", oran * float(ist["dP_P3_max_yuzde"]), "hesap:rrs.isterler (kural OT-02 × ister dP_P3_max_yuzde)",
            "tasarım ΔP/P3 = dp_tasarim_orani × izinli en büyük")
    koy("req_mdot_on", True, "ister:mdot_gs")
    koy("req_mdot", float(ist["mdot_gs"]), "ister:mdot_gs")
    koy("req_mdot_tol", float(ist["mdot_tol_yuzde"]), "ister:mdot_tol_yuzde")
    koy("req_dp_on", True, "ister:dP_P3_max_yuzde")
    koy("req_dp_max", float(ist["dP_P3_max_yuzde"]), "ister:dP_P3_max_yuzde")
    for on, (a, b), pa, pb in (("req_swirl_on", ("S_min", "S_max"), "req_swirl_min", "req_swirl_max"),
                               ("req_split_on", ("primer_pay_min_yuzde", "primer_pay_max_yuzde"), "req_split_min",
                                "req_split_max")):
        if a in ist and b in ist:
            koy(on, True, f"ister:{a}")
            koy(pa, float(ist[a]), f"ister:{a}")
            koy(pb, float(ist[b]), f"ister:{b}")
        else:
            koy(on, False, f"ister:{a}", "ister verilmedi → devre dışı")
    for on, k, p in (("req_max_od_on", "D_max_mm", "req_max_od"), ("req_max_len_on", "L_max_mm", "req_max_len"),
                     ("req_min_dt_on", "D_t_min_mm", "req_min_dt")):
        if k in ist:
            koy(on, True, f"ister:{k}")
            koy(p, float(ist[k]), f"ister:{k}")
        else:
            koy(on, False, f"ister:{k}", "ister verilmedi → devre dışı")
    yon = {"CR": (1, -1), "CO": (1, 1)}[ist["donus"]]
    koy("prim_dir", yon[0], "ister:donus")
    koy("sec_dir", yon[1], "ister:donus")
    for k, p in (("kanat_tipi_p", "prim_type"), ("kanat_tipi_s", "sec_type"), ("N_p", "prim_n"), ("N_s", "sec_n")):
        if k in ist:
            koy(p, ist[k], f"ister:{k}")
    # tek sektör can: dairesel oda (kural ME-04), liner ve plenum ölçüleri
    if "D_liner_mm" in ist:
        koy("cfd_chamber", True, "ister:D_liner_mm")
        koy("cfd_chamber_shape", "round", "kural:ME-04")
        koy("cfd_chamber_size", float(ist["D_liner_mm"]), "ister:D_liner_mm")
    if "L_liner_mm" in ist:
        koy("cfd_chamber_l", float(ist["L_liner_mm"]), "ister:L_liner_mm")
    if "D_plenum_mm" in ist:
        koy("cfd_plenum", True, "ister:D_plenum_mm")
        koy("cfd_plenum_r", 0.5 * float(ist["D_plenum_mm"]), "ister:D_plenum_mm", "yarıçap = çap / 2")
    if "L_plenum_mm" in ist:
        koy("cfd_plenum_l", float(ist["L_plenum_mm"]), "ister:L_plenum_mm")
    return out
