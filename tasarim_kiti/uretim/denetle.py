"""Örnek bankası denetimi: rastgele örneklerin araç çağrılarını yeniden çalıştırır, cevaptaki SONUÇ sayısının araç
çıktısında (aynı yuvarlamayla) geçtiğini doğrular.  python denetle.py [örnek_sayısı_mimari_başına]"""
import gzip
import json
import random
import re
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ornek_uret as V  # noqa: E402
import araclar  # noqa: E402


def sayilar(x, out):
    if isinstance(x, dict):
        for v in x.values():
            sayilar(v, out)
    elif isinstance(x, list):
        for v in x:
            sayilar(v, out)
    elif isinstance(x, (int, float)) and not isinstance(x, bool):
        out.add(V.g(x))
        for k in (3, 4):
            out.add(V.g(x * 1000, k))
    return out


def main(n=40):
    rng = random.Random(3)
    toplam = hata = 0
    for mm in ("aerojet", "turbofan", "turbosaft"):
        parcalar = sorted((KIT / "veri" / "ornekler" / mm).glob("p*.jsonl.gz"))
        sec = []
        for f in rng.sample(parcalar, min(4, len(parcalar))):
            with gzip.open(f, "rt", encoding="utf-8") as fh:
                satir = [json.loads(s) for s in fh]
            sec += [o for o in rng.sample(satir, 400) if o["cagrilar"] and "SONUÇ:" in o["cevap"]
                    and o["cagrilar"][0]["arac"].startswith("yanma-hesap_")]
        for o in rng.sample(sec, min(n, len(sec))):
            son = re.search(r"SONUÇ: ([^\s]+)", o["cevap"]).group(1)
            if not re.match(r"^-?[\d.e+-]+$", son) or o["tur"] in ("zincir", "degisiklik", "kural"):
                continue
            c = o["cagrilar"][-1]
            r = araclar.calistir(c["arac"].split("_", 1)[1], c["argumanlar"])
            ok = son in sayilar(r, set())
            toplam += 1
            hata += not ok
            if not ok:
                print("UYUŞMAZ", mm, o["id"], son, c["arac"])
    print(f"denetlenen {toplam}, uyuşmayan {hata}")
    return hata


if __name__ == "__main__":
    sys.exit(1 if main(int(sys.argv[1]) if len(sys.argv) > 1 else 40) else 0)
