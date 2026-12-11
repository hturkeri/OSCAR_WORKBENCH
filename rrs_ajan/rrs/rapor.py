"""Çalışma dizinindeki defterlerden Markdown raporu: bütün sayılar koddan gelir, kaynak sütunuyla."""
from __future__ import annotations

from pathlib import Path

from .kaynak import Defter, bicimle

BOLUMLER = (("01_on_tasarim", "Ön tasarım"), ("02_cad", "MitCad çizim"), ("03_ag", "Ağ"),
            ("04_cfd_soguk", "CFD — reaksiyonsuz"), ("05_cfd_reaktif", "CFD — reaktif"),
            ("06_optimizasyon", "Optimizasyon"))


def defterleri_bul(calisma) -> list[Path]:
    return sorted(Path(calisma).rglob("defter.json"))


def rapor(calisma, onekler=("ister.", "param.", "cikti.", "on.", "kural.", "ister_pay.", "ag.", "cfd", "opt.")) -> str:
    calisma = Path(calisma)
    satir = [f"# Radyal-radyal swirler çalışma raporu — `{calisma.name}`", "",
             "Bu rapor `rrs rapor` ile defterlerden üretildi; her sayının kaynağı yanındadır. Ajanın eklediği yorumlar "
             "`rrs denetle` ile denetlenir.", ""]
    for yol in defterleri_bul(calisma):
        d = Defter.yukle(yol)
        satir += [f"## {d.baslik or yol.parent.name} (`{yol.relative_to(calisma)}`)", "",
                  "| Ad | Değer | Birim | Kaynak |", "|---|---|---|---|"]
        for k in d.kayitlar.values():
            if onekler and not k.ad.startswith(onekler):
                continue
            if isinstance(k.deger, list):
                deger = "[" + ", ".join(bicimle(x) for x in k.deger) + "]"
            else:
                deger = bicimle(k.deger)
            satir.append(f"| `{k.ad}` | {deger} | {k.birim} | {k.kaynak} |")
        satir.append("")
    return "\n".join(satir)
