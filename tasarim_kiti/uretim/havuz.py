"""Araç sonuç havuzu: pahalı 1D koşuları (turbofan, turboşaft, AeroJET) aileler hâlinde bir kez hesaplar.

Her aile bir taban noktası ve tek değişkeni değişen 3 üyeden oluşur; değişiklik (önce–sonra) ve kök neden örnekleri
bu ailelerden üretilir. Sayıların hepsi llm/araclar.py araçlarının çıktısıdır; burada hesap yapılmaz.

    python havuz.py --aile 1500 4000 5000 --is 12      # turbofan, turboşaft, aerojet aile sayıları
Çıktı: tasarim_kiti/veri/havuz/<mimari>.jsonl.gz  (satır: {aile, uye, degisken, arac, argumanlar, sonuc})
"""
import argparse
import gzip
import json
import os
import random
import sys
from multiprocessing import Pool
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
YANMA = KIT.parent if (KIT.parent / "combustor").is_dir() else KIT / "araclar" / "yanma_ajan"
sys.path.insert(0, str(YANMA / "llm"))
CIKTI = KIT / "veri" / "havuz"
TOHUM = 20261229


def _adim(rng, a, b, s):
    return round(a + s * rng.randrange(int(round((b - a) / s)) + 1), 6)


def aile_turbofan(rng):
    t = {"m_hava_kg_s": _adim(rng, 10, 60, 0.5), "P3_Pa": _adim(rng, 15, 45, 0.5) * 1e5,
         "T3_K": _adim(rng, 700, 900, 5), "T4_K": _adim(rng, 1500, 1900, 10),
         "dP34_P3": rng.choice([0.045, 0.05, 0.055, 0.06]),
         "liner_malzemesi": rng.choice(["Haynes230", "HastelloyX", "Haynes188", "Nimonic263"]),
         "sogutma": rng.choice(["effusion", "film_slot"])}
    u = [("taban", dict(t))]
    u.append(("T4_K", {**t, "T4_K": t["T4_K"] + rng.choice([-80, -50, 50, 80])}))
    u.append(("dP34_P3", {**t, "dP34_P3": rng.choice([v for v in (0.04, 0.045, 0.05, 0.055, 0.06, 0.065)
                                                     if v != t["dP34_P3"]])}))
    u.append(("sogutma", {**t, "sogutma": "film_slot" if t["sogutma"] == "effusion" else "effusion"}))
    return "yanma_odasi_tasarla", u


def aile_turbosaft(rng):
    t = {"m_hava_kg_s": _adim(rng, 0.8, 4.0, 0.05), "P3_Pa": _adim(rng, 5, 16, 0.25) * 1e5,
         "T3_K": _adim(rng, 480, 650, 5), "T4_K": _adim(rng, 1250, 1550, 10),
         "dP34_P3": rng.choice([0.04, 0.045, 0.05, 0.055, 0.06]),
         "Rc_bolu_Ht": _adim(rng, 1.2, 2.5, 0.1), "Ht_bolu_H": _adim(rng, 0.6, 1.0, 0.05)}
    u = [("taban", dict(t))]
    u.append(("Rc_bolu_Ht", {**t, "Rc_bolu_Ht": round(min(3.0, max(0.8, t["Rc_bolu_Ht"] + rng.choice([-0.4, 0.4, 0.8]))), 6)}))
    u.append(("T4_K", {**t, "T4_K": t["T4_K"] + rng.choice([-60, -40, 40, 60])}))
    u.append(("Ht_bolu_H", {**t, "Ht_bolu_H": round(min(1.2, max(0.5, t["Ht_bolu_H"] + rng.choice([-0.15, 0.15]))), 6)}))
    return "ters_akis_tasarla", u


def aile_aerojet(rng):
    d = {"m_air_kg_s": _adim(rng, 0.30, 0.55, 0.01), "P3_Pa": _adim(rng, 2.6, 4.4, 0.1) * 1e5,
         "T3_K": _adim(rng, 420, 520, 5), "T4_K": _adim(rng, 1000, 1250, 10),
         "dP_liner_over_P3_target": rng.choice([0.025, 0.03, 0.035, 0.04, 0.045])}
    u = [("taban", {"degisiklikler": dict(d)})]
    u.append(("T4_K", {"degisiklikler": {**d, "T4_K": d["T4_K"] + rng.choice([-60, -40, 40, 60])}}))
    u.append(("m_air_kg_s", {"degisiklikler": {**d, "m_air_kg_s": round(d["m_air_kg_s"] + rng.choice([-0.05, 0.05]), 6)}}))
    u.append(("dP_liner_over_P3_target", {"degisiklikler": {**d, "dP_liner_over_P3_target": rng.choice(
        [v for v in (0.025, 0.03, 0.035, 0.04, 0.045) if v != d["dP_liner_over_P3_target"]])}}))
    return "aerojet_ister_analiz", u


AILELER = {"turbofan": aile_turbofan, "turbosaft": aile_turbosaft, "aerojet": aile_aerojet}


def _is(paket):
    import araclar
    mimari, aile_no = paket
    rng = random.Random(f"{TOHUM}-{mimari}-{aile_no}")
    arac, uyeler = AILELER[mimari](rng)
    out = []
    for i, (degisken, arg) in enumerate(uyeler):
        out.append({"aile": aile_no, "uye": i, "degisken": degisken, "arac": arac, "argumanlar": arg,
                    "sonuc": araclar.calistir(arac, arg)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aile", nargs=3, type=int, default=[1500, 4000, 5000])
    ap.add_argument("--is", dest="isci", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    a = ap.parse_args()
    CIKTI.mkdir(parents=True, exist_ok=True)
    sira = dict(zip(("turbofan", "turbosaft", "aerojet"), a.aile))
    for mimari in ("turbosaft", "aerojet", "turbofan"):  # hızlıdan yavaşa
        n = sira[mimari]
        yol = CIKTI / f"{mimari}.jsonl.gz"
        tamam = yol.with_name(f"{mimari}.tamam")
        if tamam.exists() and int(tamam.read_text()) == n:
            print(mimari, "hazır"); continue
        with Pool(a.isci) as p, gzip.open(yol, "wt", encoding="utf-8") as f:
            for k, satirlar in enumerate(p.imap(_is, [(mimari, i) for i in range(n)], chunksize=8)):
                for s in satirlar:
                    f.write(json.dumps(s, ensure_ascii=False) + "\n")
                if k % 500 == 0:
                    print(mimari, k, "/", n, flush=True)
        tamam.write_text(str(n))
        print(mimari, "bitti", flush=True)


if __name__ == "__main__":
    main()
