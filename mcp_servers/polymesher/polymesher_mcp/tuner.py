"""Logdan otomatik ayar iyileştirme (tune): ölçü çıkarımı, puan ve kural tabanlı öneri.

Yalnız standart kütüphane; mcp / Qt / numpy içe aktarmaz.  Karar mantığı burada, yürütme worker.py'de (``tune``).

İlke: yalnız AĞ KALİTESİ düğmelerine dokunulur (TUNABLE).  Geometri, yamalar, periyodik, katman sayısı/kalınlığı,
min/maxSize, çıktı yolları gibi fiziksel / tasarım kararları hiçbir zaman değiştirilmez.  Her tur, o ana kadarki en iyi
cfg'den TEK bir değişiklik dener (bir-etken-bir-zaman); iyileşmezse geri alınır.
"""
from __future__ import annotations

import math
from typing import Any, Optional

# Ayarlanabilir anahtarlar (polyMesher readConfig; v33.2).  Başka anahtar ASLA önerilmez.
TUNABLE = ("maxVolumeRatio", "volumeSizeScale", "faceTetPolish", "smoothTarget", "smoothPerturb")
IMPROVE_EPS = 0.02          # puanda en az bu kadar düşüş "iyileşme" sayılır
DEFAULT_CELL_GROWTH = 1.6   # hücre sayısı bu katı aşarsa ceza başlar


# ------------------------------------------------------------------------------------------------ ölçüler
def _f(x, default=None):
    try:
        if x is None:
            return default
        v = float(x)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def metrics(res: dict) -> dict:
    """results.mesh_result çıktısından puanlamada kullanılan ölçüler."""
    q = res.get("quality") or {}
    viol = (q.get("violations") or {})
    vr = res.get("volratio") or {}
    rt = vr.get("R_tum") or {}
    pl = ((res.get("planar") or {}).get("log") or (res.get("planar") or {}).get("record") or {})
    mesh = res.get("mesh") or {}
    verdict = res.get("verdict")
    return {
        "verdict": verdict,
        "valid": verdict in ("valid", "valid_limits_exceeded"),
        "violations": int(sum(int(v or 0) for v in viol.values())) if viol else 0,
        "non_ortho_max": _f(q.get("non_ortho_max")),
        "skewness_max": _f(q.get("skewness_max")),
        "oq_min": _f(q.get("oq_min")),
        "vr_max": _f(rt.get("max"), _f(vr.get("SC_max"))),
        "vr_p99": _f(rt.get("p99")),
        "planar_above": int(_f(pl.get("ustu_sonra"), 0) or 0),
        "faces": int(_f(mesh.get("faces"), 0) or 0),
        "cells": int(_f(mesh.get("cells"), 0) or 0),
        "total_s": _f(res.get("total_seconds")),
        "result_line": res.get("result_line"),
    }


def score(m: dict, base_cells: Optional[int] = None, cell_growth: float = DEFAULT_CELL_GROWTH) -> float:
    """Düşük = iyi.  Geçersiz ağ ve sınır ihlali baskın; sonra kalite terimleri (her biri ~0..2)."""
    if not m.get("cells") and not m.get("valid"):
        return 1e9
    j = 0.0 if m.get("valid") else 1e6
    j += 100.0 * float(m.get("violations") or 0)
    no = m.get("non_ortho_max")
    if no is not None:
        j += max(0.0, no - 40.0) / 30.0
    sk = m.get("skewness_max")
    if sk is not None:
        j += max(0.0, sk - 2.0) / 2.0
    oq = m.get("oq_min")
    if oq is not None:
        j += 2.0 * max(0.0, 0.4 - oq) / 0.4
    vr = m.get("vr_max")
    if vr is not None and vr > 1.0:
        j += math.log10(vr)
    if m.get("faces"):
        j += 0.5 * 100.0 * m.get("planar_above", 0) / max(1, m["faces"])
    if base_cells and m.get("cells"):
        j += 5.0 * max(0.0, m["cells"] / base_cells - cell_growth)
    return round(j, 4)


# ------------------------------------------------------------------------------------------------ teşhis
def diagnose(m: dict) -> list[dict]:
    """Ölçülerden okunur teşhis (Türkçe)."""
    out = []
    if not m.get("valid"):
        out.append({"kod": "gecersiz", "tr": f"Ağ geçerli değil ({m.get('verdict')}); motorun kendi onarım döngüleri "
                                              "yetmedi. Otomatik ayar yalnız kalite düğmelerini dener."})
    if m.get("violations"):
        out.append({"kod": "ihlal", "tr": f"{m['violations']} yüz/hücre kalite sınırını aşıyor."})
    vr = m.get("vr_max")
    if vr and vr > 8:
        out.append({"kod": "hacim_gecisi", "tr": f"Komşu hücre hacim oranı en çok {vr:.1f} (yumuşak geçiş için < 8 hedef)."})
    oq = m.get("oq_min")
    if oq is not None and oq < 0.25:
        out.append({"kod": "oq", "tr": f"En düşük ortogonal kalite {oq:.3f} (< 0,25)."})
    no = m.get("non_ortho_max")
    if no is not None and no > 60:
        out.append({"kod": "non_ortho", "tr": f"En büyük non-ortogonalite {no:.1f}° (> 60°)."})
    sk = m.get("skewness_max")
    if sk is not None and sk > 3:
        out.append({"kod": "skew", "tr": f"En büyük çarpıklık {sk:.2f} (> 3)."})
    return out


# ------------------------------------------------------------------------------------------------ öneri
def _cfg_value(parsed_keys: dict, key: str):
    v = parsed_keys.get(key)
    if isinstance(v, list):
        v = v[-1] if v else None
    if isinstance(v, (list, tuple)):
        v = " ".join(map(str, v))
    return v


def _num(v, default):
    try:
        return float(str(v).split()[0])
    except (TypeError, ValueError, IndexError):
        return default


def current_settings(keys: dict) -> dict:
    """cfg anahtar sözlüğünden (cfgtools.parse_cfg_text()['keys']) ayarlanabilir değerler (motor varsayılanlarıyla)."""
    mvr = _cfg_value(keys, "maxVolumeRatio")
    mvr_v = 0.0 if mvr in (None, "off", "0") else _num(mvr, 0.0)
    return {
        "maxVolumeRatio": mvr_v,                                   # 0 = kapalı
        "volumeSizeScale": _num(_cfg_value(keys, "volumeSizeScale"), 1.0),
        "faceTetPolish": str(_cfg_value(keys, "faceTetPolish") or "on"),
        "smoothTarget": str(_cfg_value(keys, "smoothTarget") or "on"),
        "smoothPerturb": str(_cfg_value(keys, "smoothPerturb") or "on"),
    }


def propose(m: dict, settings: dict, tried: set) -> list[dict]:
    """Sıralı aday listesi: [{"set": {anahtar: değer}, "neden_tr": ..., "id": ...}].  `tried`: denenmiş id'ler."""
    c: list[dict] = []
    vr = m.get("vr_max") or 0.0
    oq = m.get("oq_min")
    no = m.get("non_ortho_max") or 0.0
    sk = m.get("skewness_max") or 0.0
    mvr = settings["maxVolumeRatio"]
    vss = settings["volumeSizeScale"]
    if vr > 8 and (mvr == 0 or mvr > 8):
        c.append({"id": "mvr8", "set": {"maxVolumeRatio": 8},
                  "neden_tr": f"çekirdekte hacim oranı {vr:.1f}: maxVolumeRatio 8 ile küçük hücrelerin yüzleri büyük komşuya kaydırılır"})
    if vr > 6 and (mvr == 0 or mvr > 5):
        c.append({"id": "mvr5", "set": {"maxVolumeRatio": 5},
                  "neden_tr": f"hacim oranı hâlâ {vr:.1f}: sınır 5'e çekilir"})
    if (vr > 8 or (oq is not None and oq < 0.25) or no > 55) and vss > 0.62:
        new = round(max(0.6, vss * 0.85), 2)
        c.append({"id": f"vss{new}", "set": {"volumeSizeScale": new},
                  "neden_tr": f"çekirdek boyut hedefi {vss:g} → {new:g}: geçiş yumuşar (hücre sayısı artar)"})
    if (no > 60 or sk > 3) and settings["faceTetPolish"] == "off":
        c.append({"id": "ftp", "set": {"faceTetPolish": "on"}, "neden_tr": "yüz/tet düzeltmesi açılır"})
    if (oq is not None and oq < 0.25) and settings["smoothTarget"] == "off":
        c.append({"id": "smt", "set": {"smoothTarget": "on"}, "neden_tr": "hedefli düzgünleştirme açılır"})
    if (oq is not None and oq < 0.25) and settings["smoothPerturb"] == "off":
        c.append({"id": "smp", "set": {"smoothPerturb": "on"}, "neden_tr": "düzgünleştirme pertürbasyonu açılır"})
    return [x for x in c if x["id"] not in tried]


def apply_changes(cfg_text: str, changes: dict) -> str:
    """cfg metnine değişiklikleri uygula (anahtar varsa değiştir, yoksa ekle).  Yalnız TUNABLE anahtarlar."""
    bad = [k for k in changes if k not in TUNABLE]
    if bad:
        raise ValueError(f"ayarlanamaz anahtar: {bad}")
    lines = cfg_text.splitlines()
    for k, v in changes.items():
        val = str(v)
        done = False
        for i in range(len(lines) - 1, -1, -1):
            tok = lines[i].split("#", 1)[0].split()
            if tok and tok[0] == k:
                lines[i] = f"{k} {val}"
                done = True
                break
        if not done:
            lines.append(f"{k} {val}")
    return "\n".join(lines) + "\n"


def summary_tr(iters: list[dict], best: dict) -> str:
    if not iters:
        return "Hiç tur koşulmadı."
    b0 = iters[0]
    if best["tur"] == 0:
        return (f"{len(iters)} tur denendi; hiçbir değişiklik temel koşudan iyi çıkmadı (puan {b0['puan']}). "
                "Temel ayarlar korundu.")
    m0, mb = b0["olculer"], best["olculer"]

    def d(k, fmt="{:.3g}"):
        a, b = m0.get(k), mb.get(k)
        return f"{fmt.format(a)} → {fmt.format(b)}" if a is not None and b is not None else "?"
    return (f"{len(iters)} tur; en iyi tur {best['tur']} ({', '.join(f'{k} {v}' for k, v in best['degisiklik'].items())}). "
            f"Puan {b0['puan']} → {best['puan']}; hacim oranı en çok {d('vr_max')}, en düşük OQ {d('oq_min')}, "
            f"non-ortho en çok {d('non_ortho_max')}, çarpıklık en çok {d('skewness_max')}, hücre {d('cells', '{:.0f}')}.")
