"""2. aşama araçları: MiHAD/OSCAR CFD sonuçlarını inceleme, ölçme ve görselleştirme (ANSYS_WORKBENCH/aerojet).

Model yalnız metin okur: her araç sayıları döndürür; çizen araçlar ayrıca öğrenci için PNG yollarını verir.
Hesaplar aerojet betiklerinden gelir (bu dosya yalnız sarmalar). Okuma araçları sonuclar/*.json'u değiştirmez;
çizim/ölçüm çıktıları varsayılan olarak llm/cikti/aerojet altına yazılır.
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
SONUC = AERO / "sonuclar"
CIKTI = Path(__file__).resolve().parent / "cikti" / "aerojet"
_venv = KOK / ".venv" / "Scripts" / "python.exe"
PY = Path(os.environ.get("YANMA_PY") or (_venv if _venv.exists() else sys.executable))
# OCP (cadquery-ocp 7.9) kurulu python; Windows py başlatıcısı yoksa YANMA_PY_OCP="C:\\...\\python.exe"
PY_OCP = (os.environ.get("YANMA_PY_OCP") or "py -3.11").split()

# Modelin okuyacağı özet: her hesap grubundan yalnız skaler büyüklükler (listeler/kesitler atılır)
OZET_ATLA = {"kesitler", "sıralar", "swirler_kanalı", "dilimler_%", "x_profili", "duyarlılık", "varsayım"}


def _ad(kayit: str) -> str:
    return kayit.replace(" ", "_")


SANAL: dict = {}  # veri üretimi için sanal kayıtlar (ad -> sonuç sözlüğü); gerçek kullanımda boş


def _oku(kayit: str) -> dict:
    if kayit in SANAL:
        return SANAL[kayit]
    p = SONUC / f"{_ad(kayit)}.json"
    if not p.exists():
        raise FileNotFoundError(f"kayıt yok: {kayit}. Önce 'olc' ile ölçün; mevcutlar için 'kayitlar'.")
    return json.loads(p.read_text(encoding="utf-8"))


def _yuv(v):
    return float(f"{v:.4g}") if isinstance(v, float) else v


def _skaler(d, on=""):
    out = {}
    if not isinstance(d, dict):
        return out
    for k, v in d.items():
        if k in OZET_ATLA or isinstance(v, list):
            continue
        if isinstance(v, dict):
            out.update(_skaler(v, f"{on}{k}/"))
        else:
            out[f"{on}{k}"] = _yuv(v)
    return out


# ---------------------------------------------------------------- okuma araçları (hafif)
def kayitlar():
    """Ölçülmüş kayıtlar ve turlar.json'da olup henüz ölçülmemiş kayıtlar."""
    olculen = []
    for p in sorted(SONUC.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        gruplar = [k[:3] for k, v in d.items() if k[:1] == "h" and k[1:3].isdigit() and v]
        olculen.append({"kayit": d.get("tur"), "tip": d.get("tip"), "hesaplar": gruplar,
                        "cozucu": d.get("cozucu", "belirtilmemiş")})
    turlar = json.loads((AERO / "hesap" / "turlar.json").read_text(encoding="utf-8"))
    adlar = {o["kayit"] for o in olculen}
    return {"olculen": olculen, "olculmemis": [t for t in turlar if t not in adlar]}


def ozet(kayit: str, hesap: str | None = None):
    """Bir kaydın ölçülmüş sayıları. hesap: 'h09' gibi tek grup (boşsa hepsi)."""
    d = _oku(kayit)
    bilgi = {k: d.get(k) for k in ("tur", "tip", "yakıt_g_s", "hava_g_s", "T3_K", "p_çıkış_Pa", "r_uç_mm",
                                   "kanat_açısı", "kubbe", "cozucu")}
    gruplar = {}
    for k, v in d.items():
        if k[:1] == "h" and k[1:3].isdigit() and v and (hesap is None or k.startswith(hesap)):
            gruplar[k] = _skaler(v)
    return {"bilgi": bilgi, "hesaplar": gruplar}


TANI_ALANLARI = {
    "h01_debi_dagilimi": ["swirler_payı_%", "birincil_payı_%", "ikincil_payı_%", "seyreltme_payı_%", "son_payı_%"],
    "h02_basinc_kaybi": ["statik_kayıp_%", "toplam_kayıp_%", "liner_dp_%"],
    "h03_swirl_sayisi": ["S_x-2", "S_geometrik", "akış_açısı_x-2_derece"],
    "h04_kubbe_yapisma": ["yapışık_yay_%_0.5mm", "akışın_kubbeye_yapışan_payı_%"],
    "h05_geri_akis": ["geri_akış_hacmi_x0-30_%", "kanala_geri_debi_x-2_g_s"],
    "h06_alev_tutunma": ["karar", "sıcak_pay_x10-30_%", "alev_merkezi_x_mm"],
    "h07_karisim": ["fi_x0-30_kütle_ort", "kesit_karışmamışlığı_x100"],
    "h08_sprey": ["buharlaşan_%", "D32_mikron"],
    "h09_cikis": ["T4_K", "T_maks_K", "PF", "profil_katsayısı", "yakıt_kapanması", "güvenilir", "EI_CO_g_kg",
                  "yanma_verimi_%"],
    "h12_sureler_yukleme": ["kalış_süresi_birincil_x<30_ms", "Damköhler_ortanca"],
    "h13_ag_yakinsama": ["hücre", "iterasyon", "basınç_oynaması_%", "kütle_farkı_%", "oturmuş"],
    "h16_yakit_dengesi": ["çıkan/verilen", "kapanıyor"],
}


def tani_ozeti(kayit: str):
    """Kök neden aramak için kısa özet: her hesaptan anahtar büyüklükler, delik sıraları tablosu, liner en yükseği."""
    d = _oku(kayit)
    out = {"bilgi": {k: d.get(k) for k in ("tur", "tip", "r_uç_mm", "kanat_açısı", "kubbe", "cozucu") if d.get(k)}}
    for g, alanlar in TANI_ALANLARI.items():
        if d.get(g):
            out[g[:3]] = {a: _yuv(d[g][a]) for a in alanlar if a in d[g]}
    s1 = {(r["liner"], round(r["x_mm"], 1)): r for r in (d.get("h01_debi_dagilimi") or {}).get("sıralar", [])}
    s10 = {(r["liner"], round(r["x_mm"], 1)): r for r in (d.get("h10_jet_nufuzu") or {}).get("sıralar", [])}
    sira = []
    for key, r in s1.items():
        j = s10.get(key, {})
        sat = {"liner": r["liner"], "x_mm": _yuv(r["x_mm"]), "bölge": r.get("bölge"), "çap_mm": _yuv(r.get("çap_mm")),
               "pay_%": _yuv(r.get("pay_%")), "Cd": _yuv(r.get("Cd"))}
        if j.get("kanal_yüksekliği_mm"):
            sat["nüfuz/kanal"] = _yuv(j["nüfuz_ölçülen_mm"] / j["kanal_yüksekliği_mm"])
        sira.append(sat)
    if sira:
        out["delik_siralari"] = sira
    h = d.get("h17_liner_sicakligi")
    if h:
        out["h17"] = {y: {k: _yuv(h[y][k]) for k in ("maks_K", "maks_yeri_x_mm", ">1200K_alan_%") if k in h[y]}
                      for y in ("kubbe", "dış", "iç") if y in h}
    return out


def karsilastir(kayit_a: str, kayit_b: str, en_cok: int = 30):
    """İki kaydın ortak skaler büyüklükleri; bağıl değişime göre sıralı (fark = B - A)."""
    a, b = ozet(kayit_a)["hesaplar"], ozet(kayit_b)["hesaplar"]
    satir = []
    for g in a.keys() & b.keys():
        for k in a[g].keys() & b[g].keys():
            u, v = a[g][k], b[g][k]
            if isinstance(u, (int, float)) and isinstance(v, (int, float)) and not isinstance(u, bool) and u != v:
                bag = (v - u) / abs(u) if u else None
                satir.append({"büyüklük": f"{g}/{k}", "A": u, "B": v, "fark": _yuv(v - u),
                              "bağıl_%": _yuv(100 * bag) if bag is not None else None})
    satir.sort(key=lambda s: -abs(s["bağıl_%"] or 0))
    uyari = []
    ca, cb = _oku(kayit_a).get("cozucu"), _oku(kayit_b).get("cozucu")
    if ca != cb:
        uyari.append(f"Kayıtlar farklı çözücü sürümlerinden ({ca} / {cb}); fark yalnız tasarımdan gelmeyebilir.")
    return {"A": kayit_a, "B": kayit_b, "degisimler": satir[:en_cok], "uyarilar": uyari}


def liner(kayit: str):
    """Liner metal sıcaklığı (h17): kubbe/dış/iç en yüksek, ortalama, yer, >1200 K alan; duyarlılık özeti; resimler."""
    h = _oku(kayit).get("h17_liner_sicakligi")
    if not h:
        return {"hata": "bu kayıtta h17 yok; 'olc' ile hesap='h17' çalıştırın"}
    out = {"sac_kalınlığı_mm": h.get("sac_kalınlığı_mm"), "varsayım": h.get("varsayım")}
    for yuz in ("kubbe", "dış", "iç"):
        if yuz in h:
            out[yuz] = {k: _yuv(h[yuz][k]) for k in ("maks_K", "p99_K", "ort_K", "maks_yeri_x_mm",
                                                     "maks_yeri_açı_derece", ">1200K_alan_%", "T_ad_K") if k in h[yuz]}
    if "duyarlılık" in h:
        out["duyarlılık"] = {ad: _skaler(v) for ad, v in h["duyarlılık"].items()}
    out["resimler"] = [str(p) for p in sorted(SONUC.glob(f"{_ad(kayit)}_liner*.png"))]
    return out


def gorseller(kayit: str):
    """Kayda ait hazır resimler (öğrenciye gösterilir; model sayılar için 'ozet'/'liner' kullanır)."""
    ad = _ad(kayit)
    return {"resimler": [str(p) for p in sorted(SONUC.glob(f"{ad}*.png"))] +
            [str(p) for p in sorted(CIKTI.glob(f"{ad}*.png"))]}


def kurallar():
    """Zorunlu tasarım kuralları ve çalışma hedefleri (komut/kurallar.json)."""
    return json.loads((AERO / "komut" / "kurallar.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- çalıştıran araçlar (ağır: CFD verisi / STEP okur)
def _kos(komut, cwd=KOK, zaman=3600):
    r = subprocess.run(komut, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=zaman)
    return {"kod": r.returncode, "cikti": r.stdout[-4000:], "hata": r.stderr[-2000:]}


def olc(kayit: str, hesap: str | None = None):
    """h01-h17 hesaplarını bir kayıtta çalıştırır (CFD vakasını okur, sonuclar/<kayıt>.json yazar)."""
    k = [str(PY), str(AERO / "hesap" / "hepsi.py"), "--kok", str(KOK), "--tur", kayit]
    if hesap:
        k += ["--hesap", hesap]
    return _kos(k)


RESIM_EKI = {"kesit": "_kesit", "liner": "_liner_", "liner_3b": "_liner_3b", "tbc": "_liner_tbc",
             "liner_fark": "_liner_fark"}


def resim_sayilari(kayit: str, tur_resmi: str, kayit2: str | None = None):
    """Resmin arkasındaki sayılar (model resmi göremez; yorumu bunlarla yapar)."""
    d = _oku(kayit)
    if tur_resmi == "kesit":
        out = {}
        for g, alan in (("h03_swirl_sayisi", ["S_x-2"]), ("h05_geri_akis", ["geri_akış_hacmi_x0-30_%",
                                                                           "kanala_geri_debi_x-2_g_s"]),
                        ("h06_alev_tutunma", ["karar", "sıcak_pay_x10-30_%", "alev_merkezi_x_mm"]),
                        ("h07_karisim", ["fi_x0-30_kütle_ort", "kesit_karışmamışlığı_x100"]),
                        ("h09_cikis", ["T4_K", "T_maks_K", "PF", "yakıt_kapanması", "güvenilir"])):
            if d.get(g):
                out[g[:3]] = {k: _yuv(d[g][k]) for k in alan if k in d[g]}
        out["tip"] = d.get("tip")
        return out
    if tur_resmi in ("liner", "liner_3b"):
        o = liner(kayit)
        o.pop("resimler", None)
        return o
    if tur_resmi == "tbc":
        o = {"kaplamali": liner(kayit)}
        yalin = kayit.replace(" TBC", "")
        if yalin != kayit:
            o["kaplamasiz"] = liner(yalin)
        for v in o.values():
            if isinstance(v, dict):
                v.pop("resimler", None)
                v.pop("duyarlılık", None)
        return o
    if tur_resmi == "liner_fark":
        a, b = liner(kayit2), liner(kayit)
        return {y: {"önce": a.get(y, {}).get("maks_K"), "sonra": b.get(y, {}).get("maks_K"),
                    "fark_K": _yuv(b[y]["maks_K"] - a[y]["maks_K"]) if y in a and y in b else None}
                for y in ("kubbe", "dış", "iç")} | {"önceki_kayit": kayit2}
    return {}


def ciz(kayit: str, tur_resmi: str = "kesit", kayit2: str | None = None):
    """Resim üretir: 'kesit' (hız/sıcaklık/φ kesitleri), 'liner' (metal sıcaklığı), 'liner_3b', 'tbc',
    'liner_fark' (kayit2 -> kayit liner eğrileri üst üste). Resim yolları öğrenci için, sayılar model için."""
    CIKTI.mkdir(parents=True, exist_ok=True)
    betik = {"kesit": AERO / "komut" / "sekil.py", "liner": AERO / "hesap" / "liner_ciz.py",
             "liner_3b": AERO / "hesap" / "liner_3b.py", "tbc": AERO / "hesap" / "liner_tbc.py",
             "liner_fark": AERO / "hesap" / "liner_karsilastir.py"}[tur_resmi]
    if tur_resmi == "liner_fark":
        if not kayit2:
            return {"hata": "liner_fark için kayit2 (önceki kayıt) gerekli"}
        k = [str(PY), str(betik), kayit2, kayit]
    else:
        k = [str(PY), str(betik), kayit] + ([] if tur_resmi == "kesit" else ["--cikti", str(CIKTI)])
    sonuc = _kos(k)
    sonuc["resimler"] = [r for r in gorseller(kayit)["resimler"] if RESIM_EKI[tur_resmi] in Path(r).name]
    try:
        sonuc["sayilar"] = resim_sayilari(kayit, tur_resmi, kayit2)
    except Exception as e:  # noqa: BLE001
        sonuc["sayilar"] = {"hata": str(e)}
    return sonuc


def cad_kesit(tur: str, onceki: str | None = None):
    """Turun z = 0 CAD kesiti (STEP'ten); onceki verilirse üstüne kesikli çizilir -> turN/kesit.png."""
    k = PY_OCP + [str(AERO / "komut" / "kesit.py"), str(tur)] + ([str(onceki)] if onceki else [])
    sonuc = _kos(k, cwd=AERO / "komut")
    sonuc["resim"] = str(KOK / "calisma_mcp" / "swirler_dudak_yuvarlatma" / f"tur{tur}" / "kesit.png")
    return sonuc


def _vaka_yolu(vaka: str) -> Path:
    if vaka.upper().startswith("MCFD-"):
        return KOK / "proje_files" / "dp0" / vaka.upper() / "solution" / "case"
    return Path(vaka)


def kesit_ozet(r: dict) -> dict:
    """kesitler.json -> modele giden kısa sayılar."""
    o = {"eksen": r["eksen"]["kaynak"], "x_giris_mm": r["x_giris_mm"], "x_cikis_mm": r["x_cikis_mm"],
         "sektor_derece": r["sektor_acisi_derece"], "resimler": r["resimler"]}
    if "cikis" in r:
        o["cikis"] = r["cikis"]
    for an, R in r["alanlar"].items():
        if "hata" in R:
            o[an] = R
            continue
        e = {"eksenel_cikistan_girise": [[k["x_mm"], k["ort"], k["min"], k["maks"]] + (
            [k["geri_akis_alan_%"]] if "geri_akis_alan_%" in k else []) for k in R["eksenel"]]}
        if R.get("periyodik"):
            e["periyodik_fark"] = R["periyodik"].get("fark")
        if R.get("meridyen"):
            e["meridyen"] = [[k["aci_derece"], k["ort"], k["maks"]] for k in R["meridyen"]]
        o[an] = e
    o["sutunlar"] = "eksenel: [x_mm, ort, min, maks(, geri_akış_alan_% yalnız Ux)]; meridyen: [açı_derece, ort, maks]"
    return o


def cfd_kesitler(kayit: str | None = None, vaka: str | None = None, alanlar: str = "T,Ux,Zmean", n: int = 8,
                 aci: int = 3):
    """Geometriden bağımsız kesitler: çıkıştan girişe n eksenel kesit, periyodik yüzeyler (+fark), aradaki meridyenler."""
    k = [str(PY), str(Path(__file__).resolve().parent / "cfd_kesit.py"), "--alanlar", alanlar, "--n", str(n),
         "--aci", str(aci)]
    if kayit:
        k += ["--kayit", kayit]
        ad = kayit.replace(" ", "_")
    elif vaka:
        y = _vaka_yolu(vaka)
        k += ["--vaka", str(y)]
        ad = y.parent.parent.name if y.name == "case" else y.name
    else:
        return {"hata": "kayit ya da vaka verin"}
    s = _kos(k, cwd=Path(__file__).resolve().parent, zaman=1800)
    j = Path(__file__).resolve().parent / "cikti" / "kesitler" / ad / "kesitler.json"
    if s["kod"] != 0 or not j.exists():
        return {"hata": (s["hata"] or s["cikti"])[-800:]}
    return kesit_ozet(json.loads(j.read_text("utf-8")))


def sicak_paket(kayit: str | None = None, vaka: str | None = None):
    """OTDF kök nedeni: çıkıştaki sıcak paketi eşlenik taşınımla flame tube içinde geriye izler (geometriden bağımsız)."""
    k = [str(PY), str(Path(__file__).resolve().parent / "sicak_paket.py")]
    if kayit:
        k += ["--kayit", kayit]
        ad = kayit.replace(" ", "_")
    elif vaka:
        y = _vaka_yolu(vaka)
        k += ["--vaka", str(y)]
        ad = y.parent.parent.name if y.name == "case" else y.name
    else:
        return {"hata": "kayit ya da vaka verin"}
    s = _kos(k, cwd=Path(__file__).resolve().parent, zaman=3600)
    j = Path(__file__).resolve().parent / "cikti" / "sicak_paket" / ad / "sicak_paket.json"
    if s["kod"] != 0 or not j.exists():
        return {"hata": (s["hata"] or s["cikti"])[-800:]}
    return paket_ozet(json.loads(j.read_text("utf-8")))


def paket_ozet(r: dict) -> dict:
    o = {k: r[k] for k in ("T3_K", "T4_K", "T_maks_K", "OTDF", "sicak_paket_debi_payi", "x_yakit_basi_mm", "x_cikis_mm",
                           "gostergeler", "olasi_nedenler", "resimler")}
    o["paket_izi"] = [[d["x_mm"], d.get("paket_T_K"), d.get("bolge_T_K"), d.get("paket_Z"), d.get("bolge_Z"),
                       d.get("paket_r_yildiz"), d.get("hava_pakete_payi_orani")] for d in r["dilimler"]]
    o["sutunlar"] = "paket_izi: [x_mm, paket_T, bölge_T, paket_Z, bölge_Z, r* (0 iç-1 dış), hava payı oranı]"
    return o


def hava_dagilimi(kayit: str | None = None, vaka: str | None = None, hedef_pz_hava: float | None = None,
                  hedef_swirl: float | None = None, pz_son: float | None = None):
    """Açıklık debileri, PZ kaynak yüzdeleri, sıraların PZ'ye geri dönen payı, swirl sayısı, tasarım düzeltmesi."""
    k = [str(PY), str(Path(__file__).resolve().parent / "hava_dagilimi.py")]
    if kayit:
        k += ["--kayit", kayit]
        ad = kayit.replace(" ", "_")
    elif vaka:
        y = _vaka_yolu(vaka)
        k += ["--vaka", str(y)]
        ad = y.parent.parent.name if y.name == "case" else y.name
    else:
        return {"hata": "kayit ya da vaka verin"}
    for ad_, d in (("--hedef_pz_hava", hedef_pz_hava), ("--hedef_swirl", hedef_swirl), ("--pz_son", pz_son)):
        if d is not None:
            k += [ad_, str(d)]
    s = _kos(k, cwd=Path(__file__).resolve().parent, zaman=3600)
    j = Path(__file__).resolve().parent / "cikti" / "hava_dagilimi" / ad / "hava_dagilimi.json"
    if s["kod"] != 0 or not j.exists():
        return {"hata": (s["hata"] or s["cikti"])[-800:]}
    return hava_ozet(json.loads(j.read_text("utf-8")))


def hava_ozet(r: dict) -> dict:
    o = {"tupe_giren_g_s": r["toplam_tupe_giren_g_s"], "pz_son_x_mm": r["pz_son_x_mm"], "ayrim": r["ayrim_toleransi_h"]}
    o["gruplar"] = [[g["grup"], g["tip"], g["adet"], g["x_mm"], g.get("d_esdeger_mm"), g["debi_g_s"], g["pay_%"],
                     g.get("PZye_geri_donen_%")] for g in r["gruplar"]]
    o["bolgeler"] = [{"bolge": b["bolge"], "x_mm": b["x_mm"], "fi": b.get("fi"),
                      "kaynak_%": {k: v for k, v in b["kaynak_%"].items() if v >= 0.5}} for b in r["bolgeler"]]
    if r.get("swirl"):
        o["swirl"] = {"R_mm": r["swirl"]["R_mm"], "cikis_x_mm": r["swirl"]["cikis_x_mm"],
                      "kesitler": [[k["x_mm"], k["S"], k["geri_akis_%"]] for k in r["swirl"]["kesitler"]]}
    if r.get("tasarim"):
        o["tasarim"] = r["tasarim"]
    o["resimler"] = r["resimler"]
    o["sutunlar"] = ("gruplar: [ad, tip, adet, x_mm, d_eşdeğer_mm, debi_g_s, pay_%, PZ'ye_geri_dönen_%]; "
                     "swirl kesitleri: [x_mm, S, geri_akış_%]; ad: D=dış sıra, I=iç sıra, Y=yarık, S=soğutma")
    return o


def kural_denetle(tur_no: str):
    """Zorunlu kuralları turun STEP dosyasından ölçer (kubbe kalınlığı, birincil delik uzaklığı, 45°, göbek)."""
    return _kos(PY_OCP + [str(AERO / "komut" / "kural_denetle.py"), str(tur_no)], cwd=AERO / "komut")


def yapisal(kayit: str, step_yolu: str, ad: str):
    """Liner yapısal analizi (CalculiX): gerilme, plastik şekil değiştirme, kaplama soyulma; burkulma."""
    return _kos([str(PY), str(AERO / "hesap" / "yapisal" / "kos.py"), str(KOK), kayit, step_yolu, ad],
                cwd=CIKTI, zaman=4 * 3600)


def _f(ad, aciklama, ozellik, zorunlu):
    return {"type": "function", "function": {"name": ad, "description": aciklama,
            "parameters": {"type": "object", "properties": ozellik, "required": zorunlu}}}


_S = {"type": "string"}
ARACLAR = {
    "kayitlar": (kayitlar, _f("kayitlar", "Ölçülmüş ve ölçülmemiş CFD kayıtlarını listeler.", {}, [])),
    "ozet": (ozet, _f("ozet", "Bir CFD kaydının ölçülmüş sayıları (h01 debi, h02 basınç kaybı, h03 swirl, h04 kubbe "
                      "yapışması, h05 geri akış, h06 alev tutunma, h07 karışım, h08 sprey, h09 çıkış OTDF/RTDF/T4/verim, "
                      "h10 jet nüfuzu, h11 simetri, h12 süreler, h13 ağ/yakınsama, h14 hava kaynağı, h15 duvar gazı, "
                      "h16 yakıt dengesi, h17 liner sıcaklığı).",
                      {"kayit": {**_S, "description": "ör. 'Tur 11 it1657'"},
                       "hesap": {**_S, "description": "isteğe bağlı tek grup, ör. 'h09'"}}, ["kayit"])),
    "tani_ozeti": (tani_ozeti, _f("tani_ozeti", "Kök neden analizi için kaydın kısa özeti: her hesaptan anahtar "
                                  "büyüklükler, delik sıraları (pay, Cd, nüfuz/kanal), liner en yüksek sıcaklıkları.",
                                  {"kayit": _S}, ["kayit"])),
    "karsilastir": (karsilastir, _f("karsilastir", "İki kaydı karşılaştırır; en çok değişen büyüklükler (B - A).",
                                    {"kayit_a": _S, "kayit_b": _S}, ["kayit_a", "kayit_b"])),
    "liner": (liner, _f("liner", "Liner metal sıcaklığı: kubbe/dış/iç en yüksek ve ortalama, en sıcak nokta yeri, "
                        ">1200 K alan, duyarlılık ve resim yolları.", {"kayit": _S}, ["kayit"])),
    "gorseller": (gorseller, _f("gorseller", "Kayda ait resimlerin yolları (öğrenciye gösterilir).",
                                {"kayit": _S}, ["kayit"])),
    "kurallar": (kurallar, _f("kurallar", "Zorunlu tasarım kuralları ve çalışma hedefleri.", {}, [])),
    "olc": (olc, _f("olc", "CFD kaydında h01-h17 hesaplarını çalıştırır (uzun sürer).",
                    {"kayit": _S, "hesap": {**_S, "description": "ör. 'h09,h17'; boşsa hepsi"}}, ["kayit"])),
    "ciz": (ciz, _f("ciz", "CFD sonucunun resmini üretir: kesit (hız/sıcaklık/φ), liner (metal sıcaklığı kesit/eğri/"
                    "harita), liner_3b, tbc (kaplamalı-kaplamasız), liner_fark (kayit2 ile üst üste). Resim yollarını "
                    "öğrenciye ver; yorumu dönen 'sayilar' ile yap.",
                    {"kayit": _S, "tur_resmi": {**_S, "enum": ["kesit", "liner", "liner_3b", "tbc", "liner_fark"]},
                     "kayit2": _S}, ["kayit"])),
    "cad_kesit": (cad_kesit, _f("cad_kesit", "Turun z=0 CAD kesit resmini STEP'ten çizer (onceki verilirse üst üste); "
                                "sac kopukluğu, kanat-cidar teması gibi geometri hatalarını göstermek için.",
                                {"tur": {**_S, "description": "ör. '18'"}, "onceki": _S}, ["tur"])),
    "cfd_kesitler": (cfd_kesitler, _f("cfd_kesitler", "Herhangi bir CFD vakasından (geometri değişse de) kesit "
                                      "resimleri ve sayıları: çıkıştan girişe n eksenel kesit, iki periyodik yüzey ve "
                                      "farkları (periyodiklik denetimi), periyodik yüzeyler arası meridyen kesitleri, "
                                      "çıkış T4/OTDF. Ölçülmemiş yeni vakalar için vaka='MCFD-23' ya da klasör yolu.",
                                      {"kayit": _S, "vaka": {**_S, "description": "ör. 'MCFD-23' ya da case yolu"},
                                       "alanlar": {**_S, "description": "virgülle: T, Ux, Umag, p, Zmean, ...; "
                                                                        "varsayılan 'T,Ux,Zmean'"},
                                       "n": {"type": "integer", "description": "eksenel kesit sayısı (8)"},
                                       "aci": {"type": "integer", "description": "meridyen kesit sayısı (3)"}}, [])),
    "sicak_paket": (sicak_paket, _f("sicak_paket", "OTDF azaltma için kök neden: çıkıştaki sıcak gaz paketini flame "
                                    "tube içinde geriye izler; karışım eksikliği, seyreltme jeti nüfuzu, jetler arası "
                                    "boşluk, duvar boyunca sıcak gaz, geç yanma, paketi ıskalayan hava dilimleri. "
                                    "Geometri değişse de çalışır; yeni vaka için vaka='MCFD-23'.",
                                    {"kayit": _S, "vaka": _S}, [])),
    "hava_dagilimi": (hava_dagilimi, _f("hava_dagilimi", "Geometriden bağımsız hava dağılımı: swirler/delik sırası/"
                                        "soğutma debileri ve payları, her sıranın birincil bölgeye (PZ) geri dönen payı, "
                                        "PZ ve diğer bölgelerdeki gazın kaynak yüzdeleri ve φ, swirl sayısı. Hedef "
                                        "verilirse (hedef_pz_hava %, hedef_swirl) ilk tasarım düzeltmesini hesaplar.",
                                        {"kayit": _S, "vaka": _S, "hedef_pz_hava": {"type": "number"},
                                         "hedef_swirl": {"type": "number"},
                                         "pz_son": {"type": "number", "description": "PZ sonu x [mm]; boşsa ilk sıra"}},
                                        [])),
    "kural_denetle": (kural_denetle, _f("kural_denetle", "Zorunlu kuralları turun STEP dosyasından ölçer.",
                                        {"tur_no": {**_S, "description": "ör. '13'"}}, ["tur_no"])),
    "yapisal": (yapisal, _f("yapisal", "Liner yapısal analizi (CalculiX), çok uzun sürer.",
                            {"kayit": _S, "step_yolu": _S, "ad": _S}, ["kayit", "step_yolu", "ad"])),
}
SEMALAR = [v[1] for v in ARACLAR.values()]


def calistir(ad, argumanlar):
    if ad not in ARACLAR:
        return {"hata": f"bilinmeyen araç: {ad}"}
    try:
        return ARACLAR[ad][0](**argumanlar)
    except Exception as e:
        return {"hata": f"{type(e).__name__}: {e}"}
