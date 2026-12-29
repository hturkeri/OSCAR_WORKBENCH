"""Yerel RAG dizini: Markdown/JSON belgeleri parçalara böler, BM25 ile arar. Yalnız standart kütüphane.

    python indeks.py kur  <bilgi_dizini>
    python indeks.py ara  <bilgi_dizini> "swirler payı birincil bölge"

Türkçe için basit kök: küçük harf (İ->i, I->ı), noktalama atılır, kelimenin ilk 6 harfi kök sayılır
("swirlerin", "swirler" -> "swirle"). Öğrenciler bunu daha iyi bir kökleyici ya da gömme (embedding) modeliyle
değiştirebilir; arayüz (kur, ara) aynı kalır.
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

DOSYA = "_rag_dizin.json"
KOK = 6
K1, B = 1.5, 0.75
DUR = set("ve ile bir bu da de için ise ya veya ne gibi olarak olan daha en çok her ki mi mı mu mü the a of and to in is "
          "yapayım yapmalıyım yap yapın nasıl nedir neden lütfen bana şunu".split())
# Tek harfli olduğu için düşecek alan terimleri: y+ -> yplus, T4/T3 gibi kısaltmalar zaten iki harfli.
_ESLE = [(re.compile(r"\by\s*\+"), " yplus "), (re.compile(r"\by\s*plus\b"), " yplus ")]


def _kucuk(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def terimler(metin: str) -> list[str]:
    metin = _kucuk(metin)
    for desen, yeni in _ESLE:
        metin = desen.sub(yeni, metin)
    kel = re.findall(r"[0-9a-zçğıöşüâîû_]+", metin)
    return [k[:KOK] for k in kel if len(k) > 1 and k not in DUR]


def _parcala(metin: str, yol: str) -> list[dict]:
    """Başlıklara göre böler; uzun bölümleri ~1200 karakterlik parçalara ayırır."""
    parcalar, baslik, tampon = [], "", []

    def bosalt():
        govde = "\n".join(tampon).strip()
        for i in range(0, len(govde), 1200):
            p = govde[i:i + 1400]
            if p.strip():
                parcalar.append({"yol": yol, "baslik": baslik, "metin": p})

    for satir in metin.splitlines():
        if satir.startswith("#"):
            bosalt()
            tampon, baslik = [], satir.lstrip("#").strip()
        else:
            tampon.append(satir)
    bosalt()
    return parcalar


def kur(dizin) -> dict:
    dizin = Path(dizin)
    parcalar = []
    for f in sorted(dizin.rglob("*")):
        if f.is_file() and f.suffix.lower() in (".md", ".json", ".txt") and f.name != DOSYA:
            try:
                metin = f.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            parcalar += _parcala(metin, str(f.relative_to(dizin)).replace("\\", "/"))
    df = Counter()
    for p in parcalar:
        t = terimler(p["baslik"] + " " + p["yol"] + " " + p["metin"])
        p["tf"] = dict(Counter(t))
        p["uz"] = len(t)
        df.update(set(t))
    ort = sum(p["uz"] for p in parcalar) / max(1, len(parcalar))
    (dizin / DOSYA).write_text(json.dumps({"ort": ort, "df": df, "n": len(parcalar), "parcalar": parcalar},
                                          ensure_ascii=False), encoding="utf-8")
    return {"parca": len(parcalar), "terim": len(df)}


def ara(dizin, sorgu: str, k: int = 5) -> list[dict]:
    d = json.loads((Path(dizin) / DOSYA).read_text(encoding="utf-8"))
    n, ort, df = d["n"], d["ort"], d["df"]
    q = terimler(sorgu)
    sonuc = []
    for p in d["parcalar"]:
        s = 0.0
        for t in q:
            f = p["tf"].get(t, 0)
            if f:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * p["uz"] / ort))
        if s > 0:
            sonuc.append((s, p))
    sonuc.sort(key=lambda x: -x[0])
    return [{"puan": round(s, 3), "yol": p["yol"], "baslik": p["baslik"], "metin": p["metin"]} for s, p in sonuc[:k]]


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) >= 3 and sys.argv[1] == "kur":
        print(kur(sys.argv[2]))
    elif len(sys.argv) >= 4 and sys.argv[1] == "ara":
        for r in ara(sys.argv[2], sys.argv[3]):
            print(f"[{r['puan']}] {r['yol']} — {r['baslik']}\n{r['metin'][:300]}\n")
    else:
        print(__doc__)
