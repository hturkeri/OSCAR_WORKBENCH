"""polyMesher tam debug raporu (pm_debug.hpp: polyMesher_debug.log + polyMesher_debug.json) okuma ve teşhis.

Rapor, polyMesher `debug on|full` (cfg), `--debug` ya da `PM_DEBUG` ile açıldığında yazılır:
  * ``polyMesher_debug.json``  (sema ``polyMesher.debug/1``): aşama zaman çizelgesi, hatalar, uyarılar, RESULT,
    etiket ([TAG]) sayıları ve son satırları, zamanlayıcılar, çıkış durumu.
  * ``polyMesher_debug.log``   her satır ``[+  12.345s akim ASAMA      ] metin`` biçiminde.

Bu modül yalnız standart kütüphane kullanır; mcp içe aktarmaz.  ``diagnose`` kural tabanlı bulgular ve sıralı bir
çözüm planı üretir; Claude bunu ham log satırlarıyla (``read_section(..., 'log')``) doğrulayıp ayrıntılandırır.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Iterable, Optional

from .errors import PmMcpError

SCHEMA = "polyMesher.debug/1"
JSON_GLOB = "polyMesher_debug*.json"
_LOG_LINE = re.compile(r"^\[\+\s*([\d.]+)s (out|err|o\+e|dbg) (\S+)\s*\] ?(.*)$")
_ANNOUNCE = re.compile(r"\[DEBUG\] tam debug raporu acik \(seviye (\w+)\): log=(.*?) json=(.*)$")
_NUM = r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"

SECTIONS = ("summary", "stages", "errors", "warnings", "tags", "timers", "log", "cfg", "raw_json")

# ------------------------------------------------------------------------------------------------ bulma
def announced_paths(lines: Iterable[str]) -> Optional[dict]:
    """Koşu logundaki '[DEBUG] tam debug raporu acik ...' satırından {level, log, json} (son görülen)."""
    hit = None
    for ln in lines:
        m = _ANNOUNCE.search(ln)
        if m:
            hit = {"level": m.group(1), "log": m.group(2).strip(), "json": m.group(3).strip()}
    return hit


def find_in_dir(d: Path, max_depth: int = 3, max_entries: int = 4000) -> list[Path]:
    """d altında (en çok max_depth) polyMesher_debug*.json dosyaları, en yeni önce."""
    out: list[Path] = []
    seen = 0
    base = len(Path(d).parts)
    for root, dirs, files in os.walk(d):
        depth = len(Path(root).parts) - base
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("constant", "polyMesh", "processor0")] if depth < max_depth else []
        for f in files:
            seen += 1
            if f.startswith("polyMesher_debug") and f.endswith(".json"):
                out.append(Path(root) / f)
        if seen > max_entries:
            break
    out.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    return out


def load(json_path: Path) -> dict:
    try:
        d = json.loads(Path(json_path).read_text(encoding="utf-8", errors="replace"))
    except FileNotFoundError:
        raise PmMcpError(f"Debug raporu bulunamadı: {json_path}", code="not_found") from None
    except ValueError as exc:
        raise PmMcpError(f"Debug raporu okunamadı (yarım yazılmış olabilir, birazdan tekrar deneyin): {exc}",
                         code="io_error") from None
    if d.get("sema") != SCHEMA:
        raise PmMcpError(f"Bilinmeyen debug raporu şeması: {d.get('sema')!r} (beklenen {SCHEMA}).", code="invalid")
    d["_json"] = str(json_path)
    if not d.get("log"):
        d["log"] = str(Path(json_path).with_suffix(".log"))
    return d


def log_lines(d: dict, max_bytes: int = 64 << 20) -> list[str]:
    p = Path(d.get("log") or "")
    if not p.is_file():
        alt = Path(d["_json"]).with_suffix(".log")
        p = alt if alt.is_file() else p
    if not p.is_file():
        return []
    with open(p, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - max_bytes))
        data = f.read()
    return data.decode("utf-8", errors="replace").splitlines()


def parse_log_line(s: str) -> Optional[dict]:
    m = _LOG_LINE.match(s)
    if not m:
        return None
    return {"t": float(m.group(1)), "akim": m.group(2), "asama": "" if m.group(3) == "-" else m.group(3), "metin": m.group(4)}


def raw_lines(lines: Iterable[str]) -> list[str]:
    """Debug logundan programın kendi satırları (önek atılmış; '#' başlıkları ve dbg satırları hariç)."""
    out = []
    for s in lines:
        p = parse_log_line(s)
        if p and p["akim"] != "dbg":
            out.append(p["metin"])
    return out


# ------------------------------------------------------------------------------------------------ özet
def _norm_msg(s: str) -> str:
    s = re.sub(r"0x[0-9a-fA-F]+", "#", s)
    s = re.sub(_NUM, "#", s)
    return re.sub(r"\s+", " ", s).strip()[:160]


def grouped(msgs: list[dict], limit: int = 25) -> list[dict]:
    groups: dict[str, dict] = {}
    for m in msgs:
        k = _norm_msg(m.get("metin", ""))
        g = groups.get(k)
        if g is None:
            groups[k] = {"ornek": m.get("metin", "")[:400], "adet": 1, "ilk_t": m.get("t"), "asamalar": [m.get("asama") or "-"]}
        else:
            g["adet"] += 1
            a = m.get("asama") or "-"
            if a not in g["asamalar"]:
                g["asamalar"].append(a)
    return sorted(groups.values(), key=lambda g: (-g["adet"], g["ilk_t"] or 0))[:limit]


def summary(d: dict) -> dict:
    st = d.get("asamalar") or []
    total = float(d.get("gecen_s") or 0) or sum(max(0.0, float(s.get("sure_s") or 0)) for s in st)
    slow = sorted((s for s in st if (s.get("sure_s") or 0) > 0), key=lambda s: -s["sure_s"])[:4]
    peak = max([s.get("tepe_mb") or -1 for s in st] + [-1])
    tags = sorted((d.get("etiketler") or {}).items(), key=lambda kv: -kv[1])
    return {
        "json": d.get("_json"), "log": d.get("log"), "surum": d.get("surum"), "seviye": d.get("seviye"),
        "durum": d.get("durum"), "cikis_kodu": d.get("cikis_kodu"), "sure_s": round(total, 3), "gecis": d.get("gecis"),
        "sonuc": d.get("sonuc"), "calisan_asama": d.get("calisan_asama") or None, "cokme": d.get("cokme") or None,
        "asamalar": [{"ad": s.get("ad"), "durum": s.get("durum"), "sure_s": s.get("sure_s"), "tepe_mb": s.get("tepe_mb"),
                      "not": (s.get("not") or "")[:200]} for s in st],
        "en_yavas": [{"ad": s["ad"], "sure_s": s["sure_s"], "pay": round(s["sure_s"] / total, 3) if total else None} for s in slow],
        "tepe_bellek_mb": peak if peak > 0 else None,
        "hata_sayisi": d.get("hatalar_sayisi"), "uyari_sayisi": d.get("uyarilar_sayisi"),
        "hatalar": grouped(d.get("hatalar") or [], 10), "uyarilar": grouped(d.get("uyarilar") or [], 10),
        "etiketler": dict(tags[:40]), "satir_sayisi": d.get("satir_sayisi"),
        "anahtarlar": d.get("anahtarlar"),
    }


def read_section(d: dict, section: str = "summary", *, stage: Optional[str] = None, tag: Optional[str] = None,
                 grep: Optional[str] = None, lines: int = 200, start_line: Optional[int] = None) -> dict:
    if section not in SECTIONS:
        raise PmMcpError(f"Bilinmeyen bölüm: {section} ({', '.join(SECTIONS)}).", code="invalid")
    lines = max(1, min(int(lines), 2000))
    if section == "summary":
        return summary(d)
    if section == "stages":
        return {"asamalar": d.get("asamalar"), "calisan_asama": d.get("calisan_asama")}
    if section in ("errors", "warnings"):
        key = "hatalar" if section == "errors" else "uyarilar"
        items = d.get(key) or []
        if stage:
            items = [m for m in items if (m.get("asama") or "") == stage]
        return {"adet": d.get(key + "_sayisi"), "gruplar": grouped(items, 60), "son": items[-lines:][-80:]}
    if section == "tags":
        if tag:
            return {"etiket": tag, "adet": (d.get("etiketler") or {}).get(tag, 0),
                    "son_satirlar": (d.get("etiket_son_satirlar") or {}).get(tag, []),
                    "hint_tr": "Bütün satırlar için section='log', tag=... kullanın."}
        return {"etiketler": d.get("etiketler")}
    if section == "timers":
        t = sorted(d.get("zamanlayicilar") or [], key=lambda x: -(x.get("oz_s") or 0))
        return {"zamanlayicilar_oz_sureye_gore": t[:lines][:150]}
    if section == "cfg":
        return {"cfg": d.get("cfg"), "anahtarlar": d.get("anahtarlar"), "komut": d.get("komut")}
    if section == "raw_json":
        dd = {k: v for k, v in d.items() if not k.startswith("_")}
        return dd
    # log
    rx = None
    if grep:
        try:
            rx = re.compile(grep, re.I)
        except re.error as exc:
            raise PmMcpError(f"grep düzenli ifadesi geçersiz: {exc}", code="invalid") from None
    allines = log_lines(d)
    out = []
    for i, s in enumerate(allines, 1):
        p = parse_log_line(s)
        if p is None:
            continue
        if stage and p["asama"] != stage:
            continue
        if tag and not re.match(r"\s*\[" + re.escape(tag) + r"\]", p["metin"]):
            continue
        if rx and not rx.search(p["metin"]):
            continue
        if start_line and i < start_line:
            continue
        out.append({"n": i, **p})
    total = len(out)
    sel = out[:lines] if start_line else out[-lines:]
    return {"log": d.get("log"), "eslesen": total, "gosterilen": len(sel), "satirlar": [
        f"{x['n']}: [+{x['t']:.3f}s {x['asama'] or '-'}] {x['metin']}" for x in sel],
        "hint_tr": "Daha önceki satırlar için start_line verin; süzmek için stage / tag / grep." if total > len(sel) else ""}


# ------------------------------------------------------------------------------------------------ teşhis
# aşama -> (açıklama, öneriler)  [polyMesher.cpp kStages; docs/*.md]
STAGE_ADVICE = {
    "SURFACE": ("CAD içe aktarma / eğri ve yüzey ağı", [
        "patch tanımlarındaki yüz numaralarını inspect_geometry ile doğrulayın (no face N hatası).",
        "Çok küçük CAD kenarları için minSize'ı büyütün ya da curvatureAngle'ı gevşetin; [AUTO-SURF] ve [SURF] satırlarına bakın.",
        "mesher mimesh ise aynı cfg'yi 'mesher gmsh' ile karşılaştırın (MiMesh bir yüzü ağlayamazsa açık hata verir)."]),
    "REGIONS": ("kapalı yüzey ve bölgeler", [
        "Yüzey kapalı değil ya da kendini kesiyor olabilir: [TANI] yüzey kesişim satırlarını okuyun.",
        "Komşu yüzlerin boyut farkını azaltın (faceSize / growthRate)."]),
    "BL": ("sınır tabakası (prizma kolonları)", [
        "Katman sayısını (n) ya da growth'u azaltın, firstHeight/transition değerini geometrinin dar aralıklarına göre küçültün.",
        "Dar boşluklarda layerConstant off ya da layerTerminateAngle ile katman bitirmeyi deneyin; [BL] satırlarında 'kesis' / 'front' arayın.",
        "Sorunlu yamaları layers ... patches listesinden geçici olarak çıkararak yeri bulun."]),
    "TET": ("çekirdek tet ağı", [
        "'PLC Error' / kesişim: BL ön yüzü ya da yüzey kendini kesiyor; [TANI] satırlarında kesişen üçgenlerin konumu var.",
        "volumeSizeScale'i (0.85) düşürün ya da maxCellSize verin; tetAlgorithm delaunay ile deneyin (Gmsh).",
        "MiMesh: MIMESH_TET_ZAMAN satırlarında hangi adımda kaldığına bakın."]),
    "TETREFINE": ("tet iyileştirme", ["Tet kalitesi ([TETQ]) düşükse yüzey ağını iyileştirin (surfaceImprove on)."]),
    "POLY": ("poly dual dönüşüm", [
        "[DUAL] satırlarında reddedilen bölme / dejenere parça sayısına bakın; dualCentre blend varsayılanını koruyun.",
        "Tet kalitesini artırmak (volumeSizeScale, surfaceImprove) dual hatalarını azaltır."]),
    "BLJOIN": ("BL ile çekirdeğin birleşimi", ["Kap geçişi raporuna ([CAPTRANS]) bakın; capThicknessRatio / capGapCells'i ayarlayın."]),
    "POLYQUALITY": ("poly kalite iyileştirme", [
        "faceTetPolish on, smoothTarget/smoothPerturb on olduğundan emin olun.",
        "Non-ortho tepe değeri sınırın üstündeyse maxVolumeRatio 8 ya da 5 ve volumeSizeScale 0.85 deneyin (tune_mesh bunu otomatik dener)."]),
    "PLANAR": ("yüz düzleştirme", ["facePlanarTol'u (0.05 -> 0.1) gevşetin ya da planarSplit on bırakın; [PLANAR] satırlarına bakın."]),
    "AUTOREPAIR": ("otomatik onarım", ["[AUTO-BL] yerel onarım tutmadıysa layerJunctionThinning on deneyin."]),
    "CHECK": ("son denetim", ["[TOPOCHECK] ve kalite_ek kayıtlarına bakın; geçersiz hücrelerin konumu PM_BAD_DIAG satırlarında."]),
    "WRITE": ("dosya yazma", ["Disk dolu ya da çıktı klasörü kilitli olabilir; başka bir foamCase adı deneyin."]),
}

# hata/uyarı metni deseni -> (kod, başlık, öneriler)
PATTERNS = [
    (r"no face \d+", "yuz_yok", "Yama tanımı olmayan bir CAD yüzüne başvuruyor",
     ["inspect_geometry ile yüz numaralarını alın; edit_cfg ile patch satırını düzeltin."]),
    (r"PLC Error|self.?intersect|kesis", "kesisim", "Yüzey ya da BL ön yüzü kendini kesiyor",
     ["[TANI] satırlarındaki konumu inceleyin; o bölgede faceSize küçültün ya da katmanları azaltın."]),
    (r"bad_alloc|bellek yetersiz|out of memory", "bellek", "Bellek yetmedi",
     ["threads sayısını düşürün, maxSize/minSize büyütün ya da ağı bölgelere ayırın; tepe bellek aşama tablosunda."]),
    (r"access violation|erisim ihlali|stack overflow|yigin tasmasi|coktu", "cokme", "Program çöktü",
     ["Çöküş öncesi son satırları (son_satirlar) ve çalışan aşamayı inceleyin; aynı cfg'yi PM_THREADS=1 ile tekrar koşun."]),
    (r"invalid element|elements? remain invalid|gecersiz eleman", "gecersiz_eleman", "Ağ üretici geçersiz eleman bildirdi",
     ["İlgili CAD yüzünde boyutu küçültün; gmsh_gecersiz_eleman kaydındaki yüz numarasına bakın."]),
    (r"cannot open|cannot write|yazilamadi|permission", "dosya", "Dosya okunamadı / yazılamadı",
     ["Yolları ve izinleri kontrol edin; çıktı klasörü başka programda açık olabilir."]),
    (r"Could not recover|recover the boundary|sınır kurtar", "sinir_kurtarma", "Tet sınırı kurtarılamadı",
     ["Yüzeyde çok ince üçgenler olabilir: surfaceImprove on, minSize büyütme."]),
]


def _quality_from_lines(rl: list[str]) -> dict:
    try:
        from . import logparse
        s = logparse.parse_log_lines(rl, finished=True)
        return {"verdict": s.get("verdict"), "quality": s.get("quality"), "mesh": s.get("mesh"),
                "result_line": s.get("result_line")}
    except Exception:  # noqa: BLE001
        return {}


def diagnose(d: dict, *, with_lines: bool = True) -> dict:
    findings: list[dict] = []

    def add(prio: int, kod: str, baslik: str, kanit: list[str], oneriler: list[str], asama: Optional[str] = None):
        findings.append({"oncelik": prio, "kod": kod, "baslik": baslik, "asama": asama,
                         "kanit": [k[:400] for k in kanit[:6]], "oneriler": oneriler})

    stages = d.get("asamalar") or []
    failed = [s for s in stages if s.get("durum") in ("basarisiz", "coktu", "yarim")]
    state = d.get("durum")
    if state == "calisiyor":
        add(3, "suruyor", "Koşu hâlâ sürüyor (ya da süreç rapor kapanmadan öldü)",
            [f"çalışan aşama: {d.get('calisan_asama') or '-'}", f"geçen: {d.get('gecen_s')} s"],
            ["Bir süre sonra tekrar okuyun; süreç yoksa son satırlar çöküş yerini gösterir."], d.get("calisan_asama"))
    if d.get("cokme"):
        add(1, "cokme", "Program çöktü: " + str(d.get("cokme")), (d.get("son_satirlar") or [])[-6:],
            ["Çöküşten hemen önceki satırlar ve çalışan aşama sorunun yeridir; aynı cfg'yi PM_THREADS=1 ve debug full ile tekrar koşun.",
             "Bellek kaynaklıysa (bad_alloc) threads / boyutları düşürün."], d.get("calisan_asama"))
    for s in failed:
        name = s.get("ad")
        what, adv = STAGE_ADVICE.get(name, ("", []))
        add(1, "asama_basarisiz", f"{name} aşaması başarısız ({what})", [s.get("not") or ""], adv, name)
    errs = d.get("hatalar") or []
    warns = d.get("uyarilar") or []
    seen_codes = set()
    for rx, kod, baslik, adv in PATTERNS:
        hits = [m for m in errs + warns if re.search(rx, m.get("metin", ""), re.I)]
        if hits and kod not in seen_codes:
            seen_codes.add(kod)
            add(1 if any(m in errs for m in hits) else 2, kod, baslik,
                [f"[{m.get('asama') or '-'} +{m.get('t')}s] {m.get('metin')}" for m in hits[:4]], adv, hits[0].get("asama") or None)
    rl: list[str] = []
    if with_lines:
        rl = raw_lines(log_lines(d))
    q = _quality_from_lines(rl) if rl else {}
    res = d.get("sonuc") or ""
    if "exceed" in res or (q.get("verdict") == "limits_exceeded"):
        qual = q.get("quality") or {}
        ev = [res]
        for k in ("non_orthogonality", "skewness", "violations"):
            if qual.get(k):
                ev.append(f"{k}: {json.dumps(qual[k], ensure_ascii=False)[:300]}")
        add(2, "kalite_siniri", "Ağ geçerli ama bazı hücreler kalite sınırlarını aşıyor", ev,
            ["tune_mesh ile otomatik ayar iyileştirmeyi çalıştırın (maxVolumeRatio, volumeSizeScale, faceTetPolish, smooth*).",
             "Sınırı aşan yüzlerin BL'de mi çekirdekte mi olduğuna [POLYQ] / [OQ] / [BL] satırlarından bakın.",
             "check_mesh_quality ile en kötü hücrelerin konumunu alın."], "POLYQUALITY")
    if "INVALID" in res:
        add(1, "gecersiz_ag", "Ağ GEÇERSİZ", [res] + (d.get("etiket_son_satirlar") or {}).get("TOPOCHECK", [])[-3:],
            ["[TOPOCHECK], [CHECK] ve PM_BAD_DIAG satırlarını okuyun (section='log', tag='TOPOCHECK').",
             "Periyodik yamalar uyumsuzsa periodic tanımını ve açıyı doğrulayın."], "CHECK")
    total = float(d.get("gecen_s") or 0)
    for s in stages:
        sec = s.get("sure_s") or 0
        if total > 30 and sec > 0.45 * total:
            add(3, "yavas_asama", f"{s.get('ad')} aşaması toplam sürenin %{100 * sec / total:.0f}'i",
                [f"{s.get('ad')}: {sec:.1f} s / {total:.1f} s"],
                ["threads değerini artırın (0 = bütün çekirdekler); yüzeyi yeniden kullanmak için surface_reuse='auto'.",
                 "section='timers' ile aşamanın içindeki en pahalı zamanlayıcılara bakın."], s.get("ad"))
    peak = max([s.get("tepe_mb") or -1 for s in stages] + [-1])
    if peak > 16000:
        add(3, "yuksek_bellek", f"Tepe bellek {peak / 1024:.1f} GB", [], ["Büyük ağlarda threads'i düşürmek tepe belleği azaltır."])
    tags = d.get("etiketler") or {}
    last = d.get("etiket_son_satirlar") or {}
    for tg, kod, baslik in (("AUTO-BL", "otomatik_bl", "Otomatik BL onarımı devreye girdi"),
                            ("AUTO-SURF", "otomatik_yuzey", "Otomatik yüzey temizliği devreye girdi")):
        if tags.get(tg):
            add(3, kod, baslik, last.get(tg, [])[-3:], ["Bilgi: bu onarımlar sorunun BL/yüzeyde başladığını gösterir."])
    if not findings:
        add(3, "sorun_yok", "Debug raporunda sorun bulunmadı", [res or "RESULT yok"],
            ["Ayrıntı için section='log' ile istenen aşamanın satırlarına bakın."])
    findings.sort(key=lambda f: f["oncelik"])
    plan = []
    for f in findings:
        if f["kod"] in ("sorun_yok",):
            continue
        for o in f["oneriler"][:2]:
            if o not in plan:
                plan.append(o)
    plan = plan[:8]
    fs = [f for f in findings if f["oncelik"] == 1]
    plan_steps = [f"{i}. {p}" for i, p in enumerate(plan, 1)]
    if fs:
        plan_steps.append(f"{len(plan_steps) + 1}. Düzeltmeyi edit_cfg ile yapıp start_mesh_job(debug='full') ile tekrar koşun; "
                          "compare_runs ile önceki koşuyla karşılaştırın.")
    return {"ozet": summary(d), "bulgular": findings, "plan": plan_steps,
            "kalite": {k: v for k, v in q.items() if k in ("verdict", "quality")} if q else None,
            "hint_tr": "Kanıtı ham satırlarla doğrulamak için read_debug_report(section='log', stage=..., grep=...)."}


def describe_age(path: Path) -> str:
    try:
        age = time.time() - Path(path).stat().st_mtime
    except OSError:
        return "?"
    return f"{age:.0f} sn önce" if age < 120 else f"{age / 60:.0f} dk önce" if age < 7200 else f"{age / 3600:.1f} sa önce"
