"""Yerel güncelleme (tasarım yinelemesi) kipi: ağ ve çözüm hücrelerinin tek anahtarı.

Açıkken bir geometri değişikliğinden sonra güncelleme şöyle davranır:

* polyMesher Ağ hücresi yalnız değişen bölgeyi yeniden ağlar, önceki ağın kalanını korur
  (hücre ayarı ``yerel_yeniden_ag = otomatik``; ``engines/mesh_polymesher.py``),
* MiHAD CFD (OSCAR) ve MiHAD Corrected Çözüm hücresi başlangıç alanını önceki sonuçtan yeni ağa aktarır, taşınan delik / duvar
  saptanırsa alanı geometriyle birlikte taşır (``init_source = auto``, ``init_geometry_follow = auto``;
  ``engines/solution_oscar.py``).

Kapalıyken ikisi de olağan davranır: tam ağ, varsayılan başlangıç değerleri (``yerel_yeniden_ag = kapali``,
``init_source = none``).

Tek doğruluk kaynağı hücre ayarlarıdır; motorlar yalnız kendi hücre ayarlarını okur. Proje düzeyindeki
``options["yerel_guncelleme"]`` yalnız sonradan eklenen sistemlerin hangi kiple başlayacağını söyler. Anahtarı
çevirmek hücreleri güncel olmayan duruma düşürmez: kip bir sonraki güncellemenin *nasıl* yapılacağını belirler,
hücrenin girdisini değiştirmez.
"""
from __future__ import annotations

from typing import Any, Iterable

PROJECT_KEY = "yerel_guncelleme"     # Project.options anahtarı (yeni sistemler için varsayılan)

MESH_ENGINE = "polymesher"
SOLUTION_ENGINE = "oscar_solution"
#: önceki sonuçtan başlatmayı bilen çözüm motorları (MiHAD Corrected aynı OscarSolutionEngine'i kullanır)
SOLUTION_ENGINES = (SOLUTION_ENGINE, "oscar_corrected_solution")
ENGINES = (MESH_ENGINE, *SOLUTION_ENGINES)

LABEL = "Yerel Güncelleme"
TIP = ("Yerel güncelleme: geometri değişince ağda yalnız değişen bölge yeniden ağlanır, çözüm önceki sonuçtan "
       "başlatılır (alanlar yeni ağa aktarılır). Kapalıyken tam ağ ve varsayılan başlangıç değerleri kullanılır.")
MESH_LABEL = "Yalnız Değişen Bölgeyi Yeniden Ağla"
SOLUTION_LABEL = "Önceki Sonuçtan Başlat"


def is_solution(cell: Any) -> bool:
    """Başlangıç alanı (init_source) ayarını bilen çözüm hücresi mi?"""
    return getattr(cell, "engine_id", "") in SOLUTION_ENGINES and cell_type_name(cell) == "solution"


def cell_type_name(cell: Any) -> str:
    t = getattr(cell, "type", "")
    return str(getattr(t, "value", t) or "").lower()


def eligible(cell: Any) -> bool:
    """Bu kipi bilen hücre mi (polyMesher Ağ ya da MiHAD CFD / MiHAD Corrected Çözüm)?"""
    eid = getattr(cell, "engine_id", "")
    t = cell_type_name(cell)
    return (eid == MESH_ENGINE and t == "mesh") or (eid in SOLUTION_ENGINES and t == "solution")


def cell_on(cell: Any) -> bool | None:
    """Hücre yerel kipte mi? Uygun değilse None."""
    if not eligible(cell):
        return None
    st = getattr(cell, "settings", None) or {}
    if cell.engine_id == MESH_ENGINE:
        from workbench.engines.mesh_polymesher import yerel_setting
        return yerel_setting(st)[0] != "kapali"
    from workbench.engines.solution_oscar import init_source_of
    return init_source_of(st) != "none"


def settings_for(cell: Any, on: bool) -> dict:
    """Hücreyi kipe getiren ayar yaması (uygun değilse boş)."""
    if not eligible(cell):
        return {}
    if cell.engine_id == MESH_ENGINE:
        return {"yerel_yeniden_ag": "otomatik" if on else "kapali"}
    if on:
        st = getattr(cell, "settings", None) or {}
        cur = str(st.get("init_source") or "").strip().lower()
        # kullanıcı belirli bir kaynak (self / linked) seçmişse korunur
        patch = {"init_source": cur if cur in ("auto", "self", "linked") else "auto"}
        if "init_geometry_follow" not in st:
            patch["init_geometry_follow"] = "auto"
        return patch
    return {"init_source": "none"}


def state(cells: Iterable[Any], default: bool = False) -> str:
    """"on" | "off" | "mixed" (uygun hücre yoksa projedeki varsayılan)."""
    vals = [v for v in (cell_on(c) for c in cells) if v is not None]
    if not vals:
        return "on" if default else "off"
    if all(vals):
        return "on"
    if not any(vals):
        return "off"
    return "mixed"


def describe(cells: Iterable[Any], default: bool = False) -> dict:
    """MCP / Özellikler için özet."""
    cells = list(cells)
    rows = []
    for c in cells:
        v = cell_on(c)
        if v is not None:
            rows.append({"cell": c.uid, "type": cell_type_name(c), "on": bool(v)})
    return {"state": state(cells, default), "default_for_new_systems": bool(default), "cells": rows}
