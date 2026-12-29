"""Parçalı çözülmüş örnek bankası: mimari başına bir SQLite FTS5 dosyası (milyonlarca örnek, düşük bellek).

Düşük token'lı ajan yalnız kendi mimarisinin ve alt grubunun örneklerini, kısaltılmış biçimde alır.
Yerleşik bm25 sıralaması kullanılır; aynı çözüm yolu (tür + araç dizisi) tekrar gösterilmez.

    python ornek_fts.py kur <veri/ornekler> <hedef dizin>          # p*.jsonl.gz -> ornek_<mimari>.sqlite
    python ornek_fts.py ara <hedef dizin> "sorgu" [k] [mimari] [grup] [tur]
"""
import gzip
import json
import re
import sqlite3
import sys
from pathlib import Path

MIMARILER = ("aerojet", "turbofan", "turbosaft")
CEVAP_UZ = 600
_DURAK = {"ve", "ile", "bir", "bu", "için", "ne", "mi", "mı", "kaç", "nedir", "olur", "da", "de", "the"}


def _db(hedef, mimari):
    return Path(hedef) / f"ornek_{mimari}.sqlite"


def kur(kaynak, hedef, mimariler=MIMARILER):
    kaynak, hedef = Path(kaynak), Path(hedef)
    hedef.mkdir(parents=True, exist_ok=True)
    sonuc = {}
    for mm in mimariler:
        dosyalar = sorted((kaynak / mm).glob("p*.jsonl.gz"))
        if not dosyalar:
            continue
        yol = _db(hedef, mm)
        if yol.exists():
            yol.unlink()
        c = sqlite3.connect(yol)
        c.execute("PRAGMA journal_mode=OFF")
        c.execute("PRAGMA synchronous=OFF")
        c.execute("CREATE VIRTUAL TABLE o USING fts5(soru, araclar, grup UNINDEXED, altgrup UNINDEXED, "
                  "tur UNINDEXED, veri UNINDEXED, tokenize='unicode61 remove_diacritics 2')")
        n, gorulen = 0, set()
        for f in dosyalar:
            satirlar = []
            with gzip.open(f, "rt", encoding="utf-8") as fh:
                for s in fh:
                    o = json.loads(s)
                    if o["id"] in gorulen:
                        continue
                    gorulen.add(o["id"])
                    kisa = {k: o[k] for k in ("tur", "ajan", "konu", "soru", "cagrilar") if k in o}
                    kisa["cevap"] = o["cevap"][:CEVAP_UZ]
                    if "onay_bekleyen" in o:
                        kisa["onay_bekleyen"] = o["onay_bekleyen"]
                    satirlar.append((o["soru"], " ".join(x["arac"] for x in o["cagrilar"]), o["grup"], o["altgrup"],
                                     o["tur"], json.dumps(kisa, ensure_ascii=False)))
            c.executemany("INSERT INTO o VALUES (?,?,?,?,?,?)", satirlar)
            c.commit()
            n += len(satirlar)
        c.execute("INSERT INTO o(o) VALUES('optimize')")
        c.commit()
        c.close()
        sonuc[mm] = n
    return sonuc


def _terimler(metin):
    return list(dict.fromkeys(w for w in re.findall(r"[^\W\d_]{2,}", metin.lower()) if w not in _DURAK))[:24]


def _sorgu(metin, baglac=" OR "):
    return baglac.join(f'"{w}"' for w in _terimler(metin))


def _bul(c, q, grup, tur, n):
    kos, par = ["o MATCH ?"], [q]
    if grup:
        kos.append("grup = ?"); par.append(grup)
    if tur:
        kos.append("tur = ?"); par.append(tur)
    return c.execute(f"SELECT bm25(o), veri FROM o WHERE {' AND '.join(kos)} ORDER BY bm25(o) LIMIT ?",
                     par + [n]).fetchall()


def ara(hedef, sorgu, k=3, mimari=None, grup=None, tur=None):
    terim = _terimler(sorgu)
    if not terim:
        return {"hata": "sorgu boş"}
    secilen = []
    for mm in ([mimari] if mimari else MIMARILER):
        yol = _db(hedef, mm)
        if not yol.exists():
            continue
        c = sqlite3.connect(f"file:{yol}?mode=ro", uri=True)
        satir = []
        # önce bütün terimler (hızlı ve kesin), yetmezse terimleri azaltarak, en son herhangi biri
        for n in (len(terim), max(2, len(terim) * 2 // 3), max(1, len(terim) // 2)):
            satir = _bul(c, " AND ".join(f'"{w}"' for w in terim[:n]), grup, tur, k * 8)
            if len(satir) >= k:
                break
        if len(satir) < k:
            satir = _bul(c, _sorgu(sorgu), grup, tur, k * 8)
        c.close()
        secilen += [(p, mm, json.loads(v)) for p, v in satir]
    secilen.sort(key=lambda x: x[0])
    out, gorulen, artan = [], set(), []
    for p, mm, v in secilen:
        imza = (mm, v["tur"], tuple(x["arac"] for x in v["cagrilar"]))
        ogesi = {"mimari": mm, "puan": round(-p, 2), **v}
        if imza in gorulen:          # çeşitlilik: aynı çözüm yolu sona bırakılır
            artan.append(ogesi)
            continue
        gorulen.add(imza)
        out.append(ogesi)
    out = (out + artan)[:k]
    return {"not": "Örneklerdeki sayılar başka bir isteğe aittir; kopyalama. Yalnız araç seçimini, argüman adlarını, "
                   "birim dönüşümünü, eksik girdi/onay davranışını ve kart biçimini örnek al.", "ornekler": out}


def sayim(hedef):
    s = {}
    for mm in MIMARILER:
        y = _db(hedef, mm)
        if y.exists():
            c = sqlite3.connect(f"file:{y}?mode=ro", uri=True)
            s[mm] = c.execute("SELECT count(*) FROM o").fetchone()[0]
            c.close()
    return s


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv
    if len(a) >= 4 and a[1] == "kur":
        print(json.dumps(kur(a[2], a[3]), ensure_ascii=False))
    elif len(a) >= 4 and a[1] == "ara":
        print(json.dumps(ara(a[2], a[3], int(a[4]) if len(a) > 4 else 3, *(x or None for x in a[5:8])),
                         ensure_ascii=False, indent=1))
    else:
        print(__doc__)
