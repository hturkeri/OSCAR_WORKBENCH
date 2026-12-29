"""opencode hook'larının Python tarafı. Eklenti (eklenti/index.js) her araç çağrısında bunu çalıştırır.

Girdi (stdin, JSON):  {"olay": "once" | "sonra", "arac": "<sunucu>_<araç>", "girdi": {...}, "sonuc": ..., "gunluk": "<yol>"}
Çıktı (stdout, JSON): {"karar": "izin" | "engelle", "mesaj": "..."}

Kurallar (öğrenciler genişletir):
  1. Birim aralığı: argüman adının sonekine göre (…_Pa, …_K, …_mm, …_kg_s, FAR, phi) değer makul aralıkta mı?
     Değilse çağrı engellenir ve modele nedenini söyleyen mesaj döner (ör. bar'ı Pa'ya çevirmeyi unutmak).
  2. Korunan dosyalar: yazan araçlar orijinal model dosyalarını (KORUNAN desenleri) hedefleyemez.
  3. Sayı kaynağı günlüğü: her çağrı ve sonucu kayit/arac_gunlugu.jsonl'a yazılır. Öğrenci, cevaptaki bir sayının
     hangi araç çağrısından geldiğini buradan izler.
  4. Kopya denetimi: rag_ornek_ara'nın gösterdiği çözülmüş örnekteki bir sayı birebir argümana gelirse çağrı bir kez
     engellenir; model değeri öğrencinin isteğinden doğrulayıp yinelerse geçer.
Hook hata verirse çağrı engellenmez (güvenli taraf: izin + uyarı); bu bir eğitim aracıdır, güvenlik sınırı değildir.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import sys

ARALIK = [  # (ad deseni, en az, en çok, ipucu)
    (r"(^|_)P\d*_?Pa$|_Pa$", 1e3, 1e8, "basınç Pa olmalı: 1 bar = 1e5 Pa, 1 kPa = 1e3 Pa"),
    (r"_K$|^T\d*$", 150.0, 3500.0, "sıcaklık K olmalı: K = °C + 273.15"),
    (r"_mm$", 1e-3, 5000.0, "uzunluk mm"),
    (r"(^|_)[A-Za-z]*_m$", 1e-6, 20.0, "uzunluk m olmalı: 1 mm = 1e-3 m"),
    (r"_m2$", 1e-8, 50.0, "alan m² olmalı"),
    (r"kg_s$", 1e-6, 2000.0, "debi kg/s olmalı: 1 g/s = 1e-3 kg/s"),
    (r"^FAR$|^far$", 0.0, 0.2, "FAR kütlesel yakıt/hava oranıdır (tipik 0.01-0.05)"),
    (r"^phi", 0.0, 6.0, "eşdeğerlik oranı φ"),
]
KORUNAN = [r"AeroJET-CC-R0[12]\.mitcad$", r"[\\/]orijinal[\\/]"]
YAZAN = ("kaydet", "save", "export", "step_yaz", "revizyon", "kaydir", "write", "delete", "reset")


def _sayilar(d, yol=""):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from _sayilar(v, k)
    elif isinstance(d, list):
        for v in d:
            yield from _sayilar(v, yol)
    elif isinstance(d, (int, float)) and not isinstance(d, bool):
        yield yol, float(d)


def _metinler(d):
    if isinstance(d, dict):
        for v in d.values():
            yield from _metinler(v)
    elif isinstance(d, list):
        for v in d:
            yield from _metinler(v)
    elif isinstance(d, str):
        yield d


ORNEK_ARAC = "ornek_ara"          # rag_ornek_ara sonucu: örnek sayıları durum dosyasına yazılır
SIRADAN = {0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 8.0, 10.0, 100.0, 0.5, 0.25}   # sık geçen değerler: kopya sayılmaz


def _durum_yolu(gunluk: str):
    from pathlib import Path
    return Path(gunluk).with_name("ornek_durumu.json") if gunluk else None


def _durum_oku(gunluk: str) -> dict:
    p = _durum_yolu(gunluk)
    if p and p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {"ornek_sayilari": [], "uyarilan": []}


def _durum_yaz(gunluk: str, durum: dict):
    p = _durum_yolu(gunluk)
    if p:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(durum, ensure_ascii=False), encoding="utf-8")


def ornek_kaydet(sonuc, gunluk: str):
    """rag_ornek_ara'nın döndürdüğü örneklerin argüman sayılarını hatırlar (kopya denetimi için)."""
    if isinstance(sonuc, str):
        try:
            sonuc = json.loads(sonuc)
        except ValueError:
            return
    sayilar = set()
    for o in (sonuc or {}).get("ornekler", []):
        for c in o.get("cagrilar", []):
            sayilar.update(v for _, v in _sayilar(c.get("argumanlar") or {}) if v not in SIRADAN)
    durum = _durum_oku(gunluk)
    durum["ornek_sayilari"] = sorted(sayilar)
    _durum_yaz(gunluk, durum)


def kopya_denetle(arac: str, girdi: dict, gunluk: str):
    """Argümandaki bir sayı son gösterilen örnekten birebir kopyalanmış olabilir: ilk seferde engelle ve uyar,
    model öğrencinin değerini doğrulayıp aynı çağrıyı yinelerse izin ver (gerçek bir çakışma olabilir)."""
    durum = _durum_oku(gunluk)
    ornek = set(durum.get("ornek_sayilari", []))
    for ad, deger in _sayilar(girdi):
        if deger in ornek:
            imza = f"{arac}|{ad}|{deger:g}"
            if imza in durum.get("uyarilan", []):
                return None
            durum.setdefault("uyarilan", []).append(imza)
            _durum_yaz(gunluk, durum)
            return {"karar": "engelle",
                    "mesaj": f"Kopya denetimi: {ad} = {deger:g} az önce gösterilen çözülmüş örnekte de var. Örnek "
                             f"sayıları başka bir isteğe aittir. Bu değer öğrencinin isteğinde geçiyorsa aynı çağrıyı "
                             f"yinele; geçmiyorsa öğrencinin değerini kullan ya da ona sor."}
    return None


def once(arac: str, girdi: dict) -> dict:
    for ad, deger in _sayilar(girdi):
        for desen, en_az, en_cok, ipucu in ARALIK:
            if re.search(desen, ad) and not (en_az <= deger <= en_cok):
                return {"karar": "engelle",
                        "mesaj": f"Birim denetimi: {ad} = {deger:g} beklenen aralığın dışında [{en_az:g}, {en_cok:g}]. "
                                 f"{ipucu}. Değeri öğrencinin verdiği birimden SI'ya çevirip yeniden çağır; emin "
                                 f"değilsen öğrenciye sor."}
    if any(k in arac.lower() for k in YAZAN):
        for s in _metinler(girdi):
            if any(re.search(d, s) for d in KORUNAN):
                return {"karar": "engelle",
                        "mesaj": f"Korunan dosya: '{s}' orijinal modeldir, üzerine yazılamaz. Yeni revizyon adı kullan."}
    return {"karar": "izin", "mesaj": ""}



# Alt görev (subagent) denetimi: her görev '[etiket] açıklama' ile başlar; bir görevin oturumu (sessionID) başka
# bir etiket ya da ajan için sürdürülemez. Paralel görevlerde kartların karışmasını ve uydurulmuş oturum
# kimlikleriyle görevin hiç başlamamasını önler.
ETIKET = re.compile(r"^\s*\[([^\]]{1,40})\]")
ALT_ARAC = ("subagent", "task")


def _alt_yol(gunluk: str):
    from pathlib import Path
    return Path(gunluk).with_name("alt_gorevler.json") if gunluk else None


def _alt_oku(gunluk: str) -> dict:
    p = _alt_yol(gunluk)
    if p and p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {}


def alt_gorev_once(girdi: dict, gunluk: str):
    m = ETIKET.match(str(girdi.get("description", "")))
    if not m:
        return {"karar": "engelle",
                "mesaj": "Alt görev açıklamasını '[etiket] kısa açıklama' biçiminde yaz (ör. '[S3] nozul hesabı' ya da "
                         "'[görev-2] delik alanı'). Aynı etiketi prompt'un ilk satırına da yaz; lider kartını bu "
                         "etiketle başlatır, sen de dönen kartı etiketine göre ilgili bölüme koyarsın."}
    sid = girdi.get("sessionID") or girdi.get("session_id") or girdi.get("task_id")
    if sid:
        kayit = _alt_oku(gunluk).get(sid)
        if not kayit:
            return {"karar": "engelle",
                    "mesaj": f"'{sid}' bu çalışmada başlatılmış bir alt görev oturumu değil. sessionID vermeden yeni "
                             f"görev başlat."}
        if kayit.get("agent") != girdi.get("agent") or kayit.get("etiket") != m.group(1):
            return {"karar": "engelle",
                    "mesaj": f"'{sid}' oturumu [{kayit.get('etiket')}] görevine ({kayit.get('agent')}) ait. Başka bir "
                             f"görev ya da başka bir ajan için sessionID vermeden yeni görev başlat; bir görevin "
                             f"oturumunu yalnız aynı etiket ve aynı ajanla sürdür."}
    return None


def alt_gorev_sonra(girdi: dict, sonuc, gunluk: str):
    m = ETIKET.match(str(girdi.get("description", "")))
    metin = json.dumps(sonuc, ensure_ascii=False) if not isinstance(sonuc, str) else sonuc
    s = re.search(r"ses_[A-Za-z0-9]+", metin or "")
    p = _alt_yol(gunluk)
    if not (m and s and p):
        return
    d = _alt_oku(gunluk)
    d[s.group(0)] = {"agent": girdi.get("agent"), "etiket": m.group(1)}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

def gunluge_yaz(gunluk: str, kayit: dict):
    if not gunluk:
        return
    from pathlib import Path
    p = Path(gunluk)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False, default=str) + "\n")


def main():
    try:
        olay = json.loads(sys.stdin.read() or "{}")
        arac, girdi = olay.get("arac", ""), olay.get("girdi") or {}
        gunluk = olay.get("gunluk", "")
        karar = {"karar": "izin", "mesaj": ""}
        if olay.get("olay") == "once" and arac in ALT_ARAC:
            karar = alt_gorev_once(girdi, gunluk) or karar
        elif arac in ALT_ARAC:
            alt_gorev_sonra(girdi, olay.get("sonuc"), gunluk)
        elif olay.get("olay") == "once":
            karar = once(arac, girdi)
            if karar["karar"] == "izin" and not arac.endswith(ORNEK_ARAC):
                karar = kopya_denetle(arac, girdi, gunluk) or karar
        elif arac.endswith(ORNEK_ARAC):
            ornek_kaydet(olay.get("sonuc"), gunluk)
        gunluge_yaz(olay.get("gunluk", ""), {"zaman": _dt.datetime.now().isoformat(timespec="seconds"),
                                              "olay": olay.get("olay"), "arac": arac, "girdi": girdi,
                                              "sonuc": olay.get("sonuc"), "karar": karar["karar"]})
    except Exception as e:  # noqa: BLE001
        karar = {"karar": "izin", "mesaj": f"kanca hatası (çağrı engellenmedi): {e}"}
    sys.stdout.write(json.dumps(karar, ensure_ascii=False))


if __name__ == "__main__":
    main()
