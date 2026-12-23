"""Bölgeden bağımsız boyut alanı: tek parça modelin yüzey geçiş-1 boyut kaydı (`sizeRecordWrite`) ve bölge kayıtları.

Tek parça ağda eğri bir CAD yüzünün boyu yüzün TAMAMI üzerinden (geçiş-1 düğüm boylarının alt çeyreği) ve komşu yüzlerle
`faceSizeRatio` yayılımıyla bulunur; düzlem yüzler ve hacim, eğri yüz / eğri kaynaklarından `growthRate` ile büyür. Kesilmiş
bir bölge yalnız kendi parçasını görürse aynı yüzün parçaları bölgeden bölgeye farklı boy alır (ölçüm: eksenel swirler
sektöründe bölünmüş ağ tek parça ağın 0.58'i kadar hücre, arayüzde komşu hacim oranı ortancası 1.54). Bu modül:

* tek seferlik bölgeli kuruluşta tek parça modelin kaydını polyMesher'a yazdırır (`sizeRecordWrite` + `sizeRecordOnly on`:
  yalnız yüzey geçiş-1, ağ üretilmez) ve durum dizininde saklar (`boyut.pmb`, yüz numaraları son ağlanan geometrinin);
* her bölge için bölge yüz numaralarına çevrilmiş kayıt yazar (`sizeRecordRead`): bölgenin yüz boyları tek parça modeldeki
  değerler, ayrıca bölgenin DIŞINDA kalan (kesim düzleminin öte yanındaki) kaynaklar;
* yerel koşuda kaydı yeni geometrinin yüz numaralarına taşır: aynı kalan yüzler ve birden çok bölgeye yayılan (kesilen)
  değişen yüzler eski boyunu korur — korunan bölgelerin kaydı (ve parmak izi) değişmez, yeniden ağlanan bölge komşusuyla aynı
  boyu kullanır; tümüyle tasarım bölgesinde kalan değişen / yeni yüzler boyunu bölgenin kendi geçiş-1'inden alır. Kaynaklar
  kuruluştaki haliyle kalır (korunan bölgelerin geometrisi değişmediği için o bölgelerdeki kaynaklar geçerlidir).

Biçim (`pm_yerelboyut.hpp`): `PMBOYUT 1` / `F <yüz> <h>` / `S <x> <y> <z> <h>` / `end`. Sayılar metin olarak AYNEN taşınır
(yeniden biçimlendirilmez): korunan bölgenin kaydı bayt bayt aynı kalır.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DESTEKLENEN = (None, "auto", "uniform")


class BoyutHatasi(RuntimeError):
    pass


@dataclass
class Kayit:
    yuz: dict = field(default_factory=dict)        # yüz numarası -> h (metin)
    kaynak: list = field(default_factory=list)     # [(x, y, z, h)] metin


def acik() -> bool:
    """Kapatma anahtarı: PMYEREL_BOYUT=0 (bölge cfg'lerine `sizeRecordRead` yazılmaz, kayıt üretilmez)."""
    return os.environ.get("PMYEREL_BOYUT", "1") != "0"


def oku(yol) -> Kayit:
    k = Kayit()
    try:
        satirlar = Path(yol).read_text(encoding="ascii").splitlines()
    except (OSError, UnicodeError) as e:
        raise BoyutHatasi(f"boyut kaydı okunamadı: {yol}: {e}") from e
    if not satirlar or satirlar[0].split() != ["PMBOYUT", "1"] or satirlar[-1].strip() != "end":
        raise BoyutHatasi(f"boyut kaydı bozuk: {yol}")
    for s in satirlar[1:-1]:
        t = s.split()
        if len(t) == 3 and t[0] == "F":
            k.yuz[int(t[1])] = t[2]
        elif len(t) == 5 and t[0] == "S":
            k.kaynak.append(tuple(t[1:]))
        elif t:
            raise BoyutHatasi(f"boyut kaydı bozuk: {yol}: {s}")
    return k


def yaz(yol, k: Kayit) -> None:
    p = Path(yol)
    s = ["PMBOYUT 1"] + [f"F {i} {h}" for i, h in sorted(k.yuz.items())] + ["S " + " ".join(q) for q in k.kaynak] + ["end"]
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(s) + "\n")
    os.replace(tmp, p)


def tasi(eski: Kayit, fark: dict, kesilen: set) -> Kayit:
    """Kaydı yeni geometrinin yüz numaralarına taşır. fark: fark.yuz_farki çıktısı; kesilen: birden çok bölgede parçası olan
    YENİ yüz numaraları (değişen bir yüz ancak kesiliyorsa eski boyunu korur)."""
    y = Kayit(kaynak=list(eski.kaynak))
    for e, n in fark.get("ayni", []):
        if e in eski.yuz:
            y.yuz[n] = eski.yuz[e]
    for d in fark.get("degisen", []):
        if d["eski"] in eski.yuz and d["yeni"] in kesilen:
            y.yuz[d["yeni"]] = eski.yuz[d["eski"]]
    return y


def bolge_kaydi(k: Kayit, koken: dict, eksen: int, aralik: tuple, h_ust: float, egim: float) -> Kayit:
    """Bölgenin kaydı: yüzleri (bölge yüz numarası -> köken yüzün boyu) ve bölge aralığının DIŞINDAKİ kaynaklardan aralığa
    etkisi olabilenler (h + egim x uzaklık < h_ust)."""
    b = Kayit()
    for fid, kk in koken.items():
        if kk > 0 and kk in k.yuz:
            b.yuz[int(fid)] = k.yuz[kk]
    lo, hi = aralik
    for q in k.kaynak:
        x, h = float(q[eksen]), float(q[3])
        d = lo - x if x < lo else x - hi if x > hi else -1.0
        if d > 0.0 and h + egim * d < h_ust:
            b.kaynak.append(q)
    return b
