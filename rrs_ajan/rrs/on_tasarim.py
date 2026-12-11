"""Ön tasarım: aero isterlerinden radyal-radyal swirler parametreleri.

Yöntem (her adımın sayıları deftere kaynağıyla yazılır):
 1. Başlangıç geometrisi: Swirler Designer literatür ön ayarı (presets.py) → `literatur:<ön ayar>`.
 2. İster eşlemesi: çalışma noktası, isterler, dönüş yönü, kanat tipi/sayısı, oda/plenum → `ister:*`.
 3. Etkin alan: ΣC_d·A = ṁ / √(2ρ3ΔP) (ρ3 = P3/(R·T3)); geometrik benzerlik ölçeği k = √(ΣC_dA_gerekli / ΣC_dA_başlangıç)
    bütün swirler uzunluklarına uygulanır; ince etler imalat kuralının en küçük etine yükseltilir; D_max isteri
    aşılırsa yarıçaplar ayrıca küçültülür; venturi boğazı D_t_min isterine yükseltilir.
 4. Sayısal çözüm (scipy least_squares): primer/sekonder açı ve kanat yüksekliği b, toplam debi, primer pay ve
    kütle ağırlıklı swirl sayısı hedeflerini sağlayacak şekilde; hesap modeli Swirler Designer `design.compute`.
 5. Değerler ParamSpec ondalık basamağına yuvarlanır, isterler ve kurallar (veri/kurallar.json) denetlenir.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import isterler as ist_mod
from . import kurallar as kr
from .kaynak import Defter
from .yollar import swirler_ice_aktar

R_HAVA = 287.05  # J/kg/K — Swirler Designer design.R_AIR ile aynı olmalı (aşağıda denetlenir)

KALINLIKLAR = ("prim_t", "sec_t", "ven_wall_t", "front_t", "sep_t", "aft_t", "cup_t", "flare_t")
RADYAL = ("prim_r_in", "prim_r_out", "sec_r_in", "sec_r_out", "ven_r_in", "ven_r_throat", "cup_r", "ferrule_r",
          "noz_r")
TASARIM_KATEGORILERI = ("aero", "mekanik", "imalat")
COZUM_DEGISKENLERI = ("prim_angle", "sec_angle", "prim_b", "sec_b")


def _sw():
    design, params, presets = swirler_ice_aktar()
    return design, params, presets


def olceklenecek_anahtarlar() -> list[str]:
    """Swirler geometrisinin mm cinsinden uzunlukları (CFD alanı, isterler, jetler ve tesselasyon hariç)."""
    _d, params, _p = _sw()
    haric = {params.G_CFD, params.G_REQ, params.G_JET, params.G_OP}
    return [s.key for s in params.SPECS if s.unit == "mm" and s.group not in haric]


def on_ayar_adi(secim) -> str:
    _d, _p, presets = _sw()
    adlar = presets.preset_names()
    if secim is None or secim == "":
        return adlar[0]
    if isinstance(secim, int) or (isinstance(secim, str) and secim.isdigit()):
        return adlar[int(secim)]
    for a in adlar:
        if a == secim or a.lower().startswith(str(secim).lower()):
            return a
    raise KeyError(f"ön ayar bulunamadı: {secim}; seçenekler: {adlar}")


def hesapla(p: dict, imalat: str | None = None) -> dict:
    """Swirler Designer hesabı + kurallar. Döner {"rapor", "degerler", "hatalar", "uyarilar", "kurallar", "isterler"}."""
    design, params, _ = _sw()
    pp = params.coerce(p)
    rep = design.compute(pp)
    v = {k: x for k, x in rep.values.items() if isinstance(x, (int, float, str))}
    kural = kr.denetle(pp, v, imalat, kategoriler=TASARIM_KATEGORILERI)
    return {"rapor": rep, "degerler": v, "parametreler": dict(pp),
            "hatalar": [m for lv, m in rep.issues if lv == "error"],
            "uyarilar": [m for lv, m in rep.issues if lv == "warn"],
            "bilgiler": [m for lv, m in rep.issues if lv == "info"],
            "kurallar": kural,
            "isterler": [{"anahtar": q.key, "etiket": q.label, "deger": q.value, "sinir": q.limit, "tur": q.kind,
                          "pay": q.margin, "etkin": q.enabled, "ok": q.ok, "birim": q.unit} for q in rep.requirements]}


def _etkin_alan_gerekli(p: dict) -> float:
    """ΣC_d·A [mm²] = ṁ / √(2ρΔP)."""
    P3 = p["op_p3"] * 1e3
    rho = P3 / (R_HAVA * p["op_t3"])
    dP = P3 * p["op_dp"] / 100.0
    return (p["req_mdot"] * 1e-3) / math.sqrt(2.0 * rho * dP) * 1e6


def on_tasarim(ist: dict, cikti_dizini=None, maks_iter: int = 200) -> dict:
    design, params, presets = _sw()
    if abs(design.R_AIR - R_HAVA) > 1e-9:
        raise RuntimeError("R_HAVA Swirler Designer ile uyuşmuyor")
    d = ist_mod.dogrula(ist, "on_tasarim")
    if not d["gecerli"]:
        return {"durum": "eksik_ister", **d}
    df = Defter("on_tasarim")
    ist_mod.deftere_yaz(ist, df)
    imalat = ist["imalat"]

    def ayar(olcu):
        return kr.ayar(olcu, df)

    # 1. başlangıç geometrisi
    on_ayar = on_ayar_adi(ist.get("on_ayar"))
    p = dict(presets.get_preset(on_ayar))
    kaynak = {k: f"literatur:{on_ayar}" if k in presets.PRESETS[on_ayar] else "varsayilan:swirler.params"
              for k in p}
    # 2. isterler
    eslesen = ist_mod.swirler_parametreleri(ist, df, ayar)
    p.update(eslesen)
    kaynak.update({k: df[f"param.{k}"].kaynak for k in eslesen})
    cd0 = ayar("cd_baslangic")
    for k in ("prim_cd", "sec_cd"):
        p[k] = cd0
        kaynak[k] = "kural:OT-01"
    # imalat isterleri (en küçük et / geçit)
    for olcu, req in (("wall_min", "req_min_wall"), ("gap_min", "req_min_gap")):
        for k in kr.kurallar():
            if k.get("olcu") == olcu and imalat in k.get("imalat", []) and k["tur"] == "min":
                p[req], p[req + "_on"] = float(k["sinir"]), True
                kaynak[req] = kaynak[req + "_on"] = f"kural:{k['id']}"
    if p.get("cfd_chamber_shape") != "round":
        p["cfd_chamber_shape"] = "round"
        kaynak["cfd_chamber_shape"] = "kural:ME-04"
        if "D_liner_mm" not in ist:
            # dairesel oda çapı başlangıçta ön ayarın kare kenarıdır; CFD aşaması D_liner_mm ister
            kaynak["cfd_chamber_size"] = f"literatur:{on_ayar}"

    # 3. geometrik benzerlik ölçeği
    taban = hesapla(p, imalat)["degerler"]
    A_ger = _etkin_alan_gerekli(p)
    df.ekle("on.ACd_gerekli", A_ger, "mm²", "hesap:rrs.on_tasarim._etkin_alan_gerekli",
            "ΣC_d·A = ṁ/√(2ρ3ΔP)", ["param.op_p3", "param.op_t3", "param.op_dp", "param.req_mdot"])
    df.ekle("on.ACd_baslangic", taban["ACd"], "mm²", "hesap:swirler.design.compute", f"ön ayar: {on_ayar}")
    k = math.sqrt(A_ger / taban["ACd"])
    df.ekle("on.olcek_k", k, "", "hesap:rrs.on_tasarim", "k = √(ΣC_dA_gerekli / ΣC_dA_başlangıç)",
            ["on.ACd_gerekli", "on.ACd_baslangic"])
    wmin = float(p.get("req_min_wall", 0.0)) if p.get("req_min_wall_on") else 0.0
    for key in olceklenecek_anahtarlar():
        p[key] = float(p[key]) * k
        kaynak[key] = "hesap:rrs.on_tasarim.olcek (k)"
        if key in KALINLIKLAR and p[key] < wmin:
            p[key] = wmin
            kaynak[key] = kaynak["req_min_wall"]
    if p.get("req_max_od_on"):
        dmax = hesapla(p, imalat)["degerler"].get("D_max", 0.0)
        if dmax > p["req_max_od"]:
            kr_ = p["req_max_od"] / dmax
            df.ekle("on.radyal_olcek", kr_, "", "hesap:rrs.on_tasarim", "D_max isteri için yarıçap ölçeği",
                    ["ister.D_max_mm"])
            for key in RADYAL:
                p[key] = float(p[key]) * kr_
                kaynak[key] = "hesap:rrs.on_tasarim.radyal_olcek"
    if p.get("req_min_dt_on") and 2 * p["ven_r_throat"] < p["req_min_dt"]:
        p["ven_r_throat"] = 0.5 * p["req_min_dt"]
        kaynak["ven_r_throat"] = "ister:D_t_min_mm"
        if p["ven_r_in"] < p["ven_r_throat"]:
            p["ven_r_in"] = p["ven_r_throat"]
            kaynak["ven_r_in"] = "ister:D_t_min_mm"
    # CFD alanı swirler'ı kapsamalı: plenum ve oda isterlerden gelir; gelmediyse ön ayarınki ölçeklenmez
    # 4. sayısal çözüm
    hedef = {"m_t": float(p["req_mdot"])}
    if "primer_pay_hedef_yuzde" in ist:
        hedef["split_p"] = float(ist["primer_pay_hedef_yuzde"])
    elif p.get("req_split_on"):
        hedef["split_p"] = 0.5 * (p["req_split_min"] + p["req_split_max"])
    if "S_hedef" in ist:
        hedef["S_mw"] = float(ist["S_hedef"])
    elif p.get("req_swirl_on"):
        hedef["S_mw"] = 0.5 * (p["req_swirl_min"] + p["req_swirl_max"])
    for h, v in hedef.items():
        df.ekle(f"on.hedef.{h}", v, "", "hesap:rrs.on_tasarim (isterler aralık ortası ya da *_hedef)")
    olcek = {"m_t": p["req_mdot"] * p["req_mdot_tol"] / 100.0,
             "split_p": max(0.5 * (p["req_split_max"] - p["req_split_min"]), 1.0) if p.get("req_split_on") else 5.0,
             "S_mw": max(0.5 * (p["req_swirl_max"] - p["req_swirl_min"]), 0.05) if p.get("req_swirl_on") else 0.1}
    w_reg = ayar("geometri_benzerlik_agirligi")
    x0 = np.array([float(p[v]) for v in COZUM_DEGISKENLERI])
    specs = params.SPEC_BY_KEY
    alt = np.array([specs[v].minimum for v in COZUM_DEGISKENLERI], dtype=float)
    ust = np.array([specs[v].maximum for v in COZUM_DEGISKENLERI], dtype=float)
    x0 = np.clip(x0, alt, ust)

    def artik(x):
        q = dict(p)
        q.update(dict(zip(COZUM_DEGISKENLERI, (float(t) for t in x))))
        try:
            r = hesapla(q, imalat)
        except Exception:
            return np.full(len(hedef) + len(x) + 1, 1e3)
        if r["hatalar"]:
            return np.full(len(hedef) + len(x) + 1, 1e3)
        vals = r["degerler"]
        res = [(float(vals.get(h, np.nan)) - t) / olcek[h] for h, t in hedef.items()]
        L = vals.get("L_tot", 0.0)
        res.append(10.0 * max(0.0, L - p["req_max_len"]) / p["req_max_len"] if p.get("req_max_len_on") else 0.0)
        res += list(w_reg * (x - x0) / np.maximum(np.abs(x0), 1e-6))
        res = np.array(res, dtype=float)
        return np.where(np.isfinite(res), res, 1e3)

    from scipy.optimize import least_squares

    if np.all(artik(x0) >= 1e3):
        sonuc_x, cozum = x0, {"basarili": False, "mesaj": "başlangıç geometrisi geometrik hata veriyor"}
    else:
        sol = least_squares(artik, x0, bounds=(alt, ust), x_scale=np.maximum(np.abs(x0), 1.0), max_nfev=maks_iter)
        sonuc_x = sol.x
        cozum = {"basarili": bool(sol.success), "mesaj": sol.message, "nfev": int(sol.nfev),
                 "maliyet": float(sol.cost)}
    for v, x in zip(COZUM_DEGISKENLERI, sonuc_x):
        p[v] = float(x)
        kaynak[v] = "cozucu:scipy.least_squares (rrs.on_tasarim)"
    # 5. yuvarlama
    for key, spec in specs.items():
        if spec.kind == "float" and isinstance(p.get(key), float) and not key.startswith("req_"):
            yuv = round(p[key], spec.decimals)
            if yuv != p[key]:
                p[key] = yuv
    son = hesapla(p, imalat)
    for key, val in p.items():
        if key in specs:
            df.ekle(f"param.{key}", val, specs[key].unit, kaynak.get(key, "varsayilan:swirler.params"),
                    specs[key].label)
    for key, val in son["degerler"].items():
        if isinstance(val, (int, float)):
            df.ekle(f"cikti.{key}", val, "", "hesap:swirler.design.compute")
    kr.deftere_yaz(df, son["kurallar"])
    for q in son["isterler"]:
        if q["etkin"] and isinstance(q["pay"], (int, float)):
            df.ekle(f"ister_pay.{q['anahtar']}", q["pay"], q["birim"], "hesap:swirler.design.evaluate_requirements",
                    q["etiket"])
    ozet = {"durum": "tamam" if not son["hatalar"] else "geometri_hatasi",
            "on_ayar": on_ayar, "olcek_k": k, "cozum": cozum,
            "hedefler": hedef,
            "sonuc": {h: son["degerler"].get(h) for h in ("m_t", "split_p", "S_mw", "dp_req", "D_max", "L_tot", "D_t",
                                                         "wall_min", "gap_min")},
            "isterler_saglaniyor": bool(son["degerler"].get("req_all_ok", 0)),
            "ister_ihlal_sayisi": son["degerler"].get("req_n_viol"),
            "kural_ozeti": kr.ozet(son["kurallar"]),
            "hatalar": son["hatalar"], "uyarilar": son["uyarilar"]}
    if cikti_dizini:
        cd = Path(cikti_dizini)
        cd.mkdir(parents=True, exist_ok=True)
        params.save_json(str(cd / "tasarim.json"), p, meta={"uretici": "rrs on-tasarim", "on_ayar": on_ayar,
                                                          "imalat": imalat})
        df.kaydet(cd / "defter.json")
        import json as _j
        (cd / "ozet.json").write_text(_j.dumps(ozet, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        ozet["dosyalar"] = {"tasarim": str(cd / "tasarim.json"), "defter": str(cd / "defter.json"),
                            "ozet": str(cd / "ozet.json")}
    ozet["_parametreler"] = p
    ozet["_defter"] = df
    return ozet


def tasarim_yukle(yol) -> dict:
    _d, params, _p = _sw()
    return dict(params.load_json(str(yol)))


def tasarim_kaydet(yol, p: dict, meta: dict | None = None) -> None:
    _d, params, _p = _sw()
    params.save_json(str(yol), p, meta=meta)
