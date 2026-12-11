"""Kural veritabanı (veri/kurallar.json): ayar değerleri ve tasarım / imalat / ağ / CFD kontrolleri."""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

from .kaynak import Defter
from .yollar import VERI

KURAL_DOSYASI = VERI / "kurallar.json"


@lru_cache(maxsize=4)
def _yukle(yol: str) -> dict:
    return json.loads(Path(yol).read_text(encoding="utf-8"))


def kurallar(yol=None) -> list[dict]:
    return _yukle(str(yol or KURAL_DOSYASI))["kurallar"]


def kural(kid: str, yol=None) -> dict:
    for k in kurallar(yol):
        if k["id"] == kid:
            return k
    raise KeyError(f"kural yok: {kid}")


def ayar(olcu: str, defter: Defter | None = None, yol=None):
    """'ayar' seviyeli kuralın değeri; defter verilirse kaynağıyla yazılır."""
    for k in kurallar(yol):
        if k.get("seviye") == "ayar" and k.get("olcu") == olcu:
            if defter is not None:
                defter.ekle(f"ayar.{olcu}", k["deger"], k.get("birim", ""), f"kural:{k['id']}", k["aciklama"])
            return k["deger"]
    raise KeyError(f"ayar kuralı yok: {olcu}")


def turetilmis(p: dict, v: dict) -> dict:
    """Kurallarda kullanılan, Swirler Designer çıktısında doğrudan olmayan ölçüler."""
    out: dict = {}
    A_p = v.get("A_p")
    Rt = float(p.get("ven_r_throat", 0.0))
    if isinstance(A_p, (int, float)) and Rt > 0:
        out["venturi_kisit"] = float(p.get("prim_cd", 0.0)) * A_p / (math.pi * Rt * Rt)
    for k, pre in (("p", "prim"), ("s", "sec")):
        if p.get(f"{pre}_type") == "hole":
            out[f"delik_plaka_payi_{k}"] = float(p[f"{pre}_b"]) - float(p[f"{pre}_d"])
    oranlar = [float(p[f"{pre}_b"]) / float(p[f"{pre}_w"]) for pre in ("prim", "sec")
               if p.get(f"{pre}_type") == "slot" and float(p.get(f"{pre}_w", 0)) > 0]
    if oranlar:
        out["kanal_derinlik_orani"] = max(oranlar)
    out["sektor_oda_dairesel"] = 1 if p.get("cfd_chamber_shape") == "round" else 0
    return out


def _olcu_degeri(olcu: str, p: dict, v: dict, t: dict):
    if olcu.startswith("param:"):
        return p.get(olcu[6:])
    if olcu.startswith("turet:"):
        return t.get(olcu[6:])
    return v.get(olcu)


def _uygulanir(k: dict, p: dict, imalat: str | None) -> bool:
    if k.get("seviye") == "ayar":
        return False
    if "imalat" in k and imalat not in k["imalat"]:
        return False
    tipler = {p.get("prim_type"), p.get("sec_type")}
    if "kanat_tipi" in k and not (tipler & set(k["kanat_tipi"])):
        return False
    if "kanat_tipi_p" in k and p.get("prim_type") not in k["kanat_tipi_p"]:
        return False
    if "kanat_tipi_s" in k and p.get("sec_type") not in k["kanat_tipi_s"]:
        return False
    return True


def denetle(p: dict, v: dict, imalat: str | None, kategoriler=None, ek_olculer: dict | None = None,
            yol=None) -> list[dict]:
    """Kuralları uygular. Döner: [{id, kategori, seviye, olcu, deger, sinir, tur, pay, ok, birim, aciklama, kaynak,
    dogrulama}]. Ölçüsü hesaplanamayan kural `ok=None` ile listelenir."""
    t = turetilmis(p, v)
    if ek_olculer:
        v = {**v, **ek_olculer}
    sonuc = []
    for k in kurallar(yol):
        if kategoriler and k["kategori"] not in kategoriler:
            continue
        if not _uygulanir(k, p, imalat):
            continue
        x = _olcu_degeri(k["olcu"], p, v, t)
        lim = k["sinir"]
        if not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(float(x)):
            pay, ok = None, None
        else:
            x = float(x)
            if k["tur"] == "min":
                pay = x - lim
            elif k["tur"] == "max":
                pay = lim - x
            else:
                pay = min(x - lim[0], lim[1] - x)
            ok = pay >= -1e-9
        sonuc.append({"id": k["id"], "kategori": k["kategori"], "seviye": k["seviye"], "olcu": k["olcu"],
                      "deger": x if isinstance(x, (int, float)) else None, "sinir": lim, "tur": k["tur"], "pay": pay,
                      "ok": ok, "birim": k.get("birim", ""), "aciklama": k["aciklama"], "kaynak": k["kaynak"],
                      "dogrulama": k.get("dogrulama", "")})
    return sonuc


def ozet(sonuclar: list[dict]) -> dict:
    ihlal = [s for s in sonuclar if s["ok"] is False]
    return {"toplam": len(sonuclar), "ihlal": len(ihlal),
            "hata": sum(1 for s in ihlal if s["seviye"] == "hata"),
            "uyari": sum(1 for s in ihlal if s["seviye"] == "uyari"),
            "bilgi": sum(1 for s in ihlal if s["seviye"] == "bilgi"),
            "olculemeyen": [s["id"] for s in sonuclar if s["ok"] is None],
            "ihlaller": [{"id": s["id"], "seviye": s["seviye"], "deger": s["deger"], "sinir": s["sinir"]} for s in ihlal]}


def deftere_yaz(defter: Defter, sonuclar: list[dict], onek: str = "kural") -> None:
    for s in sonuclar:
        if s["pay"] is not None:
            defter.ekle(f"{onek}.{s['id']}.pay", s["pay"], s["birim"], "hesap:rrs.kurallar.denetle",
                        f"{s['aciklama']} sınır={s['sinir']} ({s['tur']})")
        defter.ekle(f"{onek}.{s['id']}.sinir", s["sinir"], s["birim"], f"kural:{s['id']}", s["kaynak"])
