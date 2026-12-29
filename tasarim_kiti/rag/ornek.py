"""Çözülmüş örnek bankası: YAN-AI'nin 10 katlık eğitim setinden "benzer istek nasıl çözüldü" araması.

Bu, ince ayar (LoRA) yerine kullanılan dinamik az-örnekli (few-shot) yöntemdir: model eğitilmez; her işten önce
en benzer birkaç çözülmüş örneği görür (hangi araç, hangi argüman adları, hangi birim dönüşümü, ne zaman soru
sorulur, ne zaman onay istenir). Örneklerdeki SAYILAR yeni isteğe kopyalanmaz; yalnız yol kopyalanır.

Yalnız EĞİTİM dosyaları dizine girer; test dosyaları (…_test.jsonl) değerlendirme için dışarıda kalır.

    python ornek.py kur  <veri10 klasörü> <hedef dizin> [--araclar araclar.json]
    python ornek.py ara  <hedef dizin> "sorgu" [k] [gorev]
"""
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from indeks import terimler, K1, B  # noqa: E402

BELGE = "ornekler.jsonl"
DIZIN = "_ornek_dizin.json"
KOPYA_SINIRI = 3          # aynı kalıptan (sayılar silinmiş soru + araç dizisi) en çok bu kadar örnek
CEVAP_UZ = 700


def _onek_haritasi(araclar_json):
    harita = {}
    if araclar_json and Path(araclar_json).exists():
        for sunucu, tablo in json.loads(Path(araclar_json).read_text(encoding="utf-8")).items():
            if sunucu.startswith("yanma-"):
                for ad in tablo:
                    harita.setdefault(ad, f"{sunucu}_{ad}")
    return harita


def _ozet(o, harita):
    mes = o.get("messages") or []
    cagrilar, cevap, sorular = [], "", []
    for m in mes[2:]:
        if m.get("role") == "assistant":
            for t in m.get("tool_calls") or []:
                f = t["function"]
                arg = f["arguments"] if isinstance(f["arguments"], dict) else json.loads(f["arguments"])
                cagrilar.append({"arac": harita.get(f["name"], f["name"]), "argumanlar": arg})
            if m.get("content"):
                cevap = m["content"]
        elif m.get("role") == "user":
            sorular.append(m["content"])
    return {"soru": o.get("soru") or (mes[1]["content"] if len(mes) > 1 else ""),
            "gorev": o.get("gorev"), "konu": o.get("skill") or o.get("konu") or o.get("senaryo"),
            "cagrilar": cagrilar, "ara_kullanici": sorular[:2], "cevap": cevap[:CEVAP_UZ],
            "kaynak": o.get("kaynak", "uretec")}


def kur(veri, hedef, araclar_json=None):
    veri, hedef = Path(veri), Path(hedef)
    hedef.mkdir(parents=True, exist_ok=True)
    harita = _onek_haritasi(araclar_json)
    sayac, belgeler = Counter(), []
    for f in sorted(veri.glob("*.jsonl")):
        if "test" in f.stem or "dogrulama" in f.stem or "bankasi" in f.stem:
            continue
        for satir in f.open(encoding="utf-8"):
            if not satir.strip():
                continue
            o = json.loads(satir)
            if o.get("kume") == "test":
                continue
            d = _ozet(o, harita)
            anahtar = (re.sub(r"[\d.,]+", "#", d["soru"])[:160], tuple(c["arac"] for c in d["cagrilar"]))
            if sayac[anahtar] >= KOPYA_SINIRI:
                continue
            sayac[anahtar] += 1
            d["dosya"] = f.name
            belgeler.append(d)
    df, tfler, uz = Counter(), [], []
    for d in belgeler:
        t = terimler(f'{d["soru"]} {d["gorev"]} {d["konu"] or ""} ' + " ".join(c["arac"] for c in d["cagrilar"]))
        tf = Counter(t)
        tfler.append(dict(tf))
        uz.append(len(t))
        df.update(set(t))
    with open(hedef / BELGE, "w", encoding="utf-8") as fh:
        for d in belgeler:
            fh.write(json.dumps(d, ensure_ascii=False) + "\n")
    (hedef / DIZIN).write_text(json.dumps({"n": len(belgeler), "ort": sum(uz) / max(1, len(uz)), "df": df,
                                           "tf": tfler, "uz": uz}, ensure_ascii=False), encoding="utf-8")
    return {"ornek": len(belgeler), "terim": len(df),
            "gorev": dict(Counter(d["gorev"] for d in belgeler).most_common())}


_ON = {}


def _yukle(hedef):
    hedef = str(Path(hedef).resolve())
    if hedef not in _ON:
        d = json.loads((Path(hedef) / DIZIN).read_text(encoding="utf-8"))
        d["belge"] = [json.loads(s) for s in (Path(hedef) / BELGE).read_text(encoding="utf-8").splitlines() if s.strip()]
        _ON[hedef] = d
    return _ON[hedef]


def ara(hedef, sorgu, k=3, gorev=None):
    d = _yukle(hedef)
    q = set(terimler(sorgu))
    n, ort = d["n"], d["ort"]
    puan = []
    for i, tf in enumerate(d["tf"]):
        if gorev and d["belge"][i]["gorev"] != gorev:
            continue
        s = 0.0
        for t in q:
            f = tf.get(t)
            if f:
                idf = math.log(1 + (n - d["df"][t] + 0.5) / (d["df"][t] + 0.5))
                s += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * d["uz"][i] / ort))
        if s > 0:
            puan.append((s, i))
    puan.sort(reverse=True)
    secilen, gorulen = [], set()
    for s, i in puan:
        b = d["belge"][i]
        imza = (b["gorev"], tuple(c["arac"] for c in b["cagrilar"]))
        if imza in gorulen and len(puan) > k * 3:
            continue          # çeşitlilik: aynı çözüm yolunu tekrar gösterme
        gorulen.add(imza)
        secilen.append({"puan": round(s, 2), **b})
        if len(secilen) >= k:
            break
    return {"not": "Örneklerdeki sayılar başka bir isteğe aittir; kopyalama. Yalnız araç seçimini, argüman "
                   "adlarını, birim dönüşümünü ve eksik girdi/onay davranışını örnek al.",
            "ornekler": secilen}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) >= 4 and sys.argv[1] == "kur":
        aj = sys.argv[sys.argv.index("--araclar") + 1] if "--araclar" in sys.argv else None
        print(json.dumps(kur(sys.argv[2], sys.argv[3], aj), ensure_ascii=False))
    elif len(sys.argv) >= 4 and sys.argv[1] == "ara":
        k = int(sys.argv[4]) if len(sys.argv) > 4 else 3
        g = sys.argv[5] if len(sys.argv) > 5 else None
        print(json.dumps(ara(sys.argv[2], sys.argv[3], k, g), ensure_ascii=False, indent=1))
    else:
        print(__doc__)
