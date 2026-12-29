"""Atölye araçları: öğrenci modelinin MitCad, polyMesher ve MiHAD Workbench'i kullanması için kısa araç seti.

Her araç gerçek MCP sunucusunu (ANSYS_WORKBENCH/opencode.json'daki tanımla) başlatıp tek bir araç çağırır
ya da aerojet tur betiğini çalıştırır. Şemalar kısadır, çünkü 4B modelin bağlamı ve 8 GB VRAM sınırlıdır.
Yazan araçlar (kaydet, ağ başlat, güncelle) öğrenci onayından sonra çağrılmalıdır; açıklamalarında yazar.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

_KIT_WB = Path(__file__).resolve().parents[2] / "ANSYS_WORKBENCH"  # kitle gelen ayna (betikler ve belgeler)
KOK = Path(os.environ.get("ANSYS_WORKBENCH") or _KIT_WB)
AERO = KOK / "aerojet"
_venv = KOK / ".venv" / "Scripts" / "python.exe"
PY = Path(os.environ.get("YANMA_PY") or (_venv if _venv.exists() else sys.executable))
try:  # Workbench MCP sunucuları Workbench kurulumuyla gelir (ANSYS_WORKBENCH/opencode.json)
    SUNUCULAR = json.loads((KOK / "opencode.json").read_text(encoding="utf-8"))["mcp"]["servers"]
except (OSError, ValueError, KeyError):
    SUNUCULAR = {}
SANAL: dict = {}  # eğitim verisi üretilirken araç cevapları buradan verilir (ad -> fonksiyon)


def _mcp(sunucu: str, arac: str, arg: dict, sure: float = 900):
    """Gerçek MCP sunucusunu başlatıp tek araç çağırır; metin sonucu JSON'a çevirmeyi dener."""
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    if sunucu not in SUNUCULAR:
        return {"hata": f"'{sunucu}' MCP sunucusu bulunamadı: {KOK / 'opencode.json'} yok ya da bu sunucuyu "
                        "tanımlamıyor. ANSYS_WORKBENCH ortam değişkenini Workbench kurulum klasörüne ayarlayın."}
    c = SUNUCULAR[sunucu]
    p = StdioServerParameters(command=c["command"][0], args=c["command"][1:],
                              env={**os.environ, **c.get("environment", {})})

    async def kos():
        with anyio.fail_after(sure):
            async with stdio_client(p) as (r, w):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    return await s.call_tool(arac, arg)

    res = anyio.run(kos)
    metin = "\n".join(getattr(x, "text", "") for x in res.content)
    try:
        out = json.loads(metin)
    except ValueError:
        out = {"metin": metin[:6000]}
    if getattr(res, "is_error", False) or getattr(res, "isError", False):
        out = {"hata": out}
    return out


def _betik(args: list[str], sure: float = 3600, cwd=AERO):
    k = [str(PY)] + args
    r = subprocess.run(k, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=sure,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return {"donus": r.returncode, "cikti": r.stdout[-5000:], "hata": r.stderr[-1500:] if r.returncode else ""}


# ---------------------------------------------------------------- tur betikleri (aerojet/komut)
def tur_durum(tur: str | None = None):
    return _betik([str(AERO / "komut" / "tur.py"), "durum"] + ([str(tur)] if tur else []), 120)


def tur_bekle(tur: str, iterasyon: int, dakika: int = 180):
    return _betik([str(AERO / "komut" / "tur.py"), "bekle", str(tur), "--it", str(iterasyon), "--dk", str(dakika)],
                  dakika * 60 + 120)


def tur_kayit(tur: str, iterasyon: int | None = None):
    return _betik([str(AERO / "komut" / "tur.py"), "kayit", str(tur)] + (["--it", str(iterasyon)] if iterasyon else []))


def ag_hazirla(tur: str, onceki: str):
    return _betik([str(AERO / "komut" / "ag_hazirla.py"), str(tur), "--onceki", str(onceki)])


def vaka(islem: str, tur: str, onceki: str | None = None):
    return _betik([str(AERO / "komut" / "vaka.py"), islem, str(tur)] + (["--onceki", str(onceki)] if onceki else []))


# ---------------------------------------------------------------- MitCad
def mitcad_belgeler():
    return _mcp("mitcad", "document_list", {})


def mitcad_ac(yol: str):
    return _mcp("mitcad", "document_open", {"path": yol})


def mitcad_parametreler():
    return _mcp("mitcad", "model_query", {"query": {"query": "parameters"}})


def mitcad_parametre_ayarla(degisiklikler: dict):
    kom = [{"cmd": "set_parameter", "name": k, "expression": str(v)} for k, v in degisiklikler.items()]
    return _mcp("mitcad", "model_command", {"command": kom, "hints": False})


def mitcad_kaydet(yol: str):
    return _mcp("mitcad", "document_save", {"path": yol})


def mitcad_step_yaz(yol: str):
    return _mcp("mitcad", "model_export", {"path": yol})


# ---------------------------------------------------------------- polyMesher
def ag_dogrula(cfg: str):
    return _mcp("polymesher", "validate_cfg", {"cfg_path": cfg})


def ag_baslat(cfg: str):
    return _mcp("polymesher", "start_mesh_job", {"cfg_path": cfg, "auto_tune": False})


def ag_bekle(job_id: str):
    return _mcp("polymesher", "wait_job", {"job_id": job_id, "timeout_sec": 600}, 700)


def ag_sonucu(job_id: str):
    return ag_kisalt(_mcp("polymesher", "get_mesh_result", {"job_id": job_id}))


def ag_kisalt(d):
    """get_mesh_result çıktısının karar için gereken kısmı (4B modelin bağlamı için)."""
    if "hata" in d:
        return d
    q = d.get("quality") or {}
    return {"karar": d.get("verdict"), "sonuc": d.get("result_line"), "sure_s": d.get("total_seconds"),
            "hucre": (d.get("mesh") or {}).get("cells"),
            "kalite": {k: q.get(k) for k in ("non_ortho_max", "non_ortho_avg", "skewness_max", "oq_below",
                                            "negative_volumes", "limits", "violations")},
            "uyarilar": (d.get("warnings_tr") or [])[:6], "hatalar": d.get("errors") or [],
            "foam_case": (d.get("source") or {}).get("foam_case")}


def ag_gunlugu(job_id: str, filtre: str = "errors"):
    return _mcp("polymesher", "tail_job_log", {"job_id": job_id, "filter": filtre, "lines": 60})


# ---------------------------------------------------------------- MiHAD Workbench
def proje_ozeti(son: int = 8):
    d = _mcp("workbench", "describe_project", {"detail": "brief"})
    if "hata" in d:
        return d
    sis = [{"harf": x["letter"], "baslik": x["title"], "sablon": x["template_id"],
            "hucreler": {c["uid"]: c["state"] for c in x["cells"] if c.get("owned")}}
           for x in d.get("systems", []) if not x.get("retired")]
    return {"proje": d.get("path"), "sistem_sayisi": len(sis), "son_sistemler": sis[-son:]}


def sistem_ekle(sablon: str, baslik: str, aktar_from: str | None = None):
    a = {"template_id": sablon, "title": baslik}
    if aktar_from:
        a["transfer_from"] = aktar_from
    return _mcp("workbench", "add_system", a)


def hucre_ayarla(hucre: str, ayarlar: dict):
    return _mcp("workbench", "set_cell_settings", {"cell": hucre, "settings": ayarlar})


def proje_kaydet():
    return _mcp("workbench", "save_project", {})


def guncelle(hucre: str):
    return _mcp("workbench", "update", {"scope": "cell", "target": hucre})


def guncelleme_durumu(update_id: str):
    d = _mcp("workbench", "get_update_status", {"update_id": update_id, "wait_sec": 40, "log_lines": 8})
    if isinstance(d, dict) and isinstance(d.get("log"), list):
        d["log"] = d["log"][-8:]
    return d


def kural_denetle(tur: str):
    import aerojet_araclar
    return aerojet_araclar.kural_denetle(str(tur))


def olc(kayit: str):
    import aerojet_araclar
    return aerojet_araclar.olc(kayit)


def guncelleme_durdur(update_id: str):
    return _mcp("workbench", "cancel_update", {"update_id": update_id})


def _f(ad, aciklama, ozellik, gerekli):
    return {"type": "function", "function": {"name": ad, "description": aciklama,
                                             "parameters": {"type": "object", "properties": ozellik,
                                                            "required": gerekli}}}


_S = {"type": "string"}
_T = {"type": "string", "description": "tur numarası, ör. 18"}
_I = {"type": "integer"}
YAZAR = " Yazan işlem: öğrenci onayından sonra çağır."
ARACLAR = {
    "tur_durum": (tur_durum, _f("tur_durum", "Turların aşaması (CAD/kural/ağ/koşu/ölçüm), koşan iş ve boş disk. Yalnız okur.",
                                {"tur": _T}, [])),
    "tur_bekle": (tur_bekle, _f("tur_bekle", "Koşuda istenen iterasyonun kaydı yazılana kadar bekler (0 yazıldı, 3 koşu "
                                "durdu, 4 süre doldu).", {"tur": _T, "iterasyon": _I, "dakika": _I}, ["tur", "iterasyon"])),
    "tur_kayit": (tur_kayit, _f("tur_kayit", "Ölçülecek kaydı turlar.json'a ekler; sonra olc ile ölç.",
                                {"tur": _T, "iterasyon": _I}, ["tur"])),
    "mitcad_belgeler": (mitcad_belgeler, _f("mitcad_belgeler", "MitCad'de açık belgeler ve izinli klasörler.", {}, [])),
    "mitcad_ac": (mitcad_ac, _f("mitcad_ac", "MitCad'de .mitcad modelini açar.", {"yol": _S}, ["yol"])),
    "mitcad_parametreler": (mitcad_parametreler, _f("mitcad_parametreler", "Açık modelin yayınlanmış parametreleri "
                                                    "(OL/IL delik çapları, SW_* swirler ölçüleri) ve değerleri.", {}, [])),
    "mitcad_parametre_ayarla": (mitcad_parametre_ayarla, _f(
        "mitcad_parametre_ayarla", "Açık modelde parametreleri değiştirir, ör. {\"OL4_d\": \"7.0 mm\", "
        "\"SW_Vane_angle\": \"40 deg\"}. Bir turda en çok 3 ölçü." + YAZAR,
        {"degisiklikler": {"type": "object"}}, ["degisiklikler"])),
    "mitcad_kaydet": (mitcad_kaydet, _f("mitcad_kaydet", "Modeli yeni adla kaydeder (turN/turN.mitcad); önceki turun "
                                        "dosyasının üzerine yazma." + YAZAR, {"yol": _S}, ["yol"])),
    "mitcad_step_yaz": (mitcad_step_yaz, _f("mitcad_step_yaz", "Akış gövdesini STEP olarak yazar (turN/cc.step)." + YAZAR,
                                            {"yol": _S}, ["yol"])),
    "kural_on": (None, None),
    "ag_hazirla": (ag_hazirla, _f("ag_hazirla", "Ağ klasörünü önceki turun ayarlarıyla hazırlar (geometri, yüz numaraları, "
                                  "birincil jet inceltme gövdeleri). 'UYARI' çıkarsa sürdürme.",
                                  {"tur": _T, "onceki": _T}, ["tur", "onceki"])),
    "ag_dogrula": (ag_dogrula, _f("ag_dogrula", "polyMesher mesh.cfg dosyasını doğrular.", {"cfg": _S}, ["cfg"])),
    "ag_baslat": (ag_baslat, _f("ag_baslat", "polyMesher ağ işini başlatır, job_id döner. Uzun sürer." + YAZAR,
                                {"cfg": _S}, ["cfg"])),
    "ag_bekle": (ag_bekle, _f("ag_bekle", "Ağ işini en çok 10 dk bekler; finished false ise yeniden çağır.",
                              {"job_id": _S}, ["job_id"])),
    "ag_sonucu": (ag_sonucu, _f("ag_sonucu", "Ağ sonucu: karar, hücre sayısı, non-ortho, skewness, sınır tabakası.",
                                {"job_id": _S}, ["job_id"])),
    "ag_gunlugu": (ag_gunlugu, _f("ag_gunlugu", "Ağ işinin günlüğü; filtre 'errors' ya da 'stages'.",
                                  {"job_id": _S, "filtre": _S}, ["job_id"])),
    "kural_denetle": (kural_denetle, _f("kural_denetle", "Zorunlu CAD kurallarını turun STEP dosyasından ölçer (kubbe "
                                        "1.0 mm, birincil uzaklık oranı ≥ 0.5, köşe ≤ 45°, göbek 4.6 mm). 0 dönmezse ağa geçme.",
                                        {"tur": _T}, ["tur"])),
    "olc": (olc, _f("olc", "Kaydı h01-h17 hesaplarıyla ölçer (önce tur_kayit). Sonra tani_ozeti/ozet ile incelenir.",
                    {"kayit": {"type": "string", "description": "ör. 'Tur 18 it500'"}}, ["kayit"])),
    "proje_ozeti": (proje_ozeti, _f("proje_ozeti", "MiHAD Workbench proje şeması: son sistemler, hücre durumları.", {}, [])),
    "sistem_ekle": (sistem_ekle, _f("sistem_ekle", "Şemaya sistem ekler: 'external_data' (ağ) ya da 'mihad_corrected' "
                                    "(çözücü; aktar_from = ağ hücresi). Başlık 'Tur N' ile başlamalı." + YAZAR,
                                    {"sablon": _S, "baslik": _S, "aktar_from": _S}, ["sablon", "baslik"])),
    "hucre_ayarla": (hucre_ayarla, _f("hucre_ayarla", "Hücre ayarlarını yazar, ör. çözüm hücresine {\"run_mode\": "
                                      "\"parallel\", \"nprocs\": 6, \"init_source\": \"none\", \"iterations\": 3000}." + YAZAR,
                                      {"hucre": _S, "ayarlar": {"type": "object"}}, ["hucre", "ayarlar"])),
    "proje_kaydet": (proje_kaydet, _f("proje_kaydet", "MiHAD projesini kaydeder." + YAZAR, {}, [])),
    "vaka": (vaka, _f("vaka", "Çözücü vakası betiği: 'hazirla' (önceki turun ayarları + FGM tablosu; onceki gerekli), "
                      "'kontrol' (0 dönmeli), 'bounded' (it. 500'den önce).",
                      {"islem": _S, "tur": _T, "onceki": _T}, ["islem", "tur"])),
    "guncelle": (guncelle, _f("guncelle", "Bir hücreyi günceller (ağ, kurulum ya da çözüm; çözüm = koşuyu başlatır), "
                              "update_id döner." + YAZAR, {"hucre": _S}, ["hucre"])),
    "guncelleme_durumu": (guncelleme_durumu, _f("guncelleme_durumu", "Güncellemeyi 40 s bekler; finished true olana dek "
                                                "yinele.", {"update_id": _S}, ["update_id"])),
    "guncelleme_durdur": (guncelleme_durdur, _f("guncelleme_durdur", "Koşuyu nazikçe durdurur (yazar ve durur). Yalnız "
                                                "öğrenci isterse.", {"update_id": _S}, ["update_id"])),
}
ARACLAR.pop("kural_on")
SEMALAR = [s for _, s in ARACLAR.values()]


def calistir(ad: str, args: dict):
    if ad in SANAL:
        return SANAL[ad](args)
    if ad not in ARACLAR:
        return {"hata": f"bilinmeyen araç: {ad}"}
    try:
        return ARACLAR[ad][0](**(args or {}))
    except Exception as e:  # noqa: BLE001
        return {"hata": f"{type(e).__name__}: {e}"}
