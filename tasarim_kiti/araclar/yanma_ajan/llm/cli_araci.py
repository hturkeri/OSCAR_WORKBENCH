"""`python -m combustor ...` komutlarını MCP aracı olarak açar (yalnız öğrenci kitinde).

Skill'ler sayıyı `python -m combustor run/analyze/validate/audit/sweep/...` komutlarından almayı söyler. Ajanların
kabuk (shell) izni yoktur; bu araç o komutları güvenli bir çerçevede çalıştırır:
  - yalnız izinli alt komutlar,
  - çalışma klasörü kitin yanma_ajan aynası (requirements/, models/, runs/ göreli yolları burada),
  - yazma yolları bu klasörün içinde kalmalı; var olan .mitcad'in ve orijinal modellerin üzerine yazılmaz.
Model hesabı kendisi yapmaz; bu araç yoksa ya da hata verirse durur ve hatayı bildirir.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]          # kit/araclar/yanma_ajan
IZINLI = ("validate", "run", "analyze", "sweep", "audit", "mitcad-info", "compare-cfd", "tune", "move-holes", "reverse-flow")
YAZAN = {"tune": "--out-mitcad", "move-holes": "--out"}
CIKTI_BAYRAK = {"-o", "--out", "--out-mitcad"}
KORUNAN = re.compile(r"AeroJET-CC-R0[12]\.mitcad$", re.I)


def _icerde(yol: str) -> Path | None:
    p = (KOK / yol).resolve() if not Path(yol).is_absolute() else Path(yol).resolve()
    try:
        p.relative_to(KOK)
    except ValueError:
        return None
    return p


def combustor(komut: str, argumanlar: list | None = None, sure_s: int = 900) -> dict:
    argumanlar = [str(a) for a in (argumanlar or [])]
    if komut not in IZINLI:
        return {"hata": f"izinsiz alt komut: {komut}. İzinli: {', '.join(IZINLI)}"}
    for i, a in enumerate(argumanlar):
        if a in CIKTI_BAYRAK and i + 1 < len(argumanlar):
            hedef = _icerde(argumanlar[i + 1])
            if hedef is None:
                return {"hata": f"çıktı yolu kit klasörünün dışında: {argumanlar[i + 1]}. runs/<ad> ya da "
                                "models/<yeni revizyon>.mitcad kullanın."}
            if hedef.suffix.lower() == ".mitcad" and (hedef.exists() or KORUNAN.search(hedef.name)):
                return {"hata": f"{hedef.name} var ya da orijinal model: üzerine yazılmaz. Yeni revizyon adı verin."}
    if komut in YAZAN and YAZAN[komut] not in argumanlar:
        return {"hata": f"{komut} için {YAZAN[komut]} <models/yeni_revizyon.mitcad> gerekli"}
    k = [sys.executable, "-m", "combustor", komut] + argumanlar
    try:
        r = subprocess.run(k, cwd=KOK, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=sure_s, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        return {"hata": f"zaman aşımı ({sure_s} s)"}
    sonuc = {"komut": "python -m combustor " + " ".join([komut] + argumanlar), "donus": r.returncode,
             "cikti": r.stdout[-12000:]}
    if r.returncode != 0:
        sonuc["hata"] = (r.stderr or r.stdout)[-4000:] or f"dönüş kodu {r.returncode}"
    try:
        sonuc["json"] = json.loads(r.stdout)
        sonuc.pop("cikti")
    except ValueError:
        pass
    return sonuc


ARACLAR = {
    "combustor": (combustor, {"type": "function", "function": {
        "name": "combustor",
        "description": "Skill'lerde geçen `python -m combustor <komut> ...` komutunu çalıştırır (validate, run, analyze, "
                       "sweep, audit, mitcad-info, compare-cfd, tune, move-holes). Göreli yollar requirements/, models/, "
                       "runs/ klasörlerine göredir. Ör. {\"komut\": \"run\", \"argumanlar\": [\"requirements/"
                       "ornek_annular_turbofan.json\", \"-o\", \"runs/ornek\"]}; {\"komut\": \"analyze\", \"argumanlar\": "
                       "[\"requirements/aerojet_cc_r02.json\", \"-o\", \"runs/r02\"]}. tune/move-holes yeni .mitcad yazar.",
        "parameters": {"type": "object", "properties": {
            "komut": {"type": "string", "enum": list(IZINLI)},
            "argumanlar": {"type": "array", "items": {"type": "string"},
                           "description": "komut satırı argümanları, sırayla"}},
            "required": ["komut"]}}}),
}


def calistir(ad: str, argumanlar: dict) -> dict:
    if ad not in ARACLAR:
        return {"hata": f"bilinmeyen araç: {ad}"}
    try:
        return ARACLAR[ad][0](**argumanlar)
    except Exception as e:  # model hatalı argüman verebilir
        return {"hata": f"{type(e).__name__}: {e}"}
