"""OSCAR Private yetenek profili (İP-F8) - FoamStudio kopyasında desteklenmeyen seçeneklerin TEK tablosu.

Bu kopya (bilesenler/oscar_private/GUI) FoamStudio'yla birebir aynı görünür; tek fark çözücünün OpenFOAM yerine
OSCAR Private olmasıdır. OSCAR Private'ın çözemeyeceği seçenekler arayüzde gri/seçilemez gösterilir
(araç ipucu: UNSUPPORTED_TIP). Tablo İP-F3 çeviricisinin (workbench/engines/oscar_private_foamstudio.py,
`translate`) "error" ürettiği alanlarla birebir eşleşir; çevirici değişirse yalnız bu dosya güncellenir.

Bu modülün tablo kısmı saf Python'dur (Qt yok); `apply_policy` Qt pencere/iletişim kutularına uygular.
"""
from __future__ import annotations

import re

UNSUPPORTED_TIP = "OSCAR Private bu seçeneği desteklemiyor"
NEEDS_OPENFOAM_TIP = "OSCAR Private bu seçeneği desteklemiyor (OpenFOAM aracı gerektirir)"

# --------------------------------------------------------------------------------------------- yetenek tablosu
# (FoamStudio model alanı yolu, desteklenmeyen değer(ler), açıklama) - F3 çeviricisinin "error" listesi.
# Değer None ise alan değerden bağımsız olarak koşula bağlıdır (açıklamaya bakın).
UNSUPPORTED: list[tuple[str, tuple, str]] = [
    ("general.solver_type", ("density-based",), "yoğunluk tabanlı çözücü"),
    ("general.time", ("transient",), "zamana bağlı çözüm"),
    ("general.gravity", (True,), "enerji açıkken yerçekimi (kaldırma)"),
    ("models.viscous.model", ("spalart-allmaras", "les", "inviscid", "transition", "rsm",
                              "sas", "des"), "Spalart-Allmaras, LES"),
    ("models.viscous.kw_variant", ("standard",), "standart k-omega (yalnız SST)"),
    ("models.viscous.ke_variant", ("rng",), "RNG k-epsilon (standart ve realizable var)"),
    ("models.species", ("fgm",), "tür / FGM yanma modeli"),
    ("models.dpm.enabled", (True,), "ayrık faz (sprey / DPM)"),
    ("models.ignition.enabled", (True,), "ateşleme modeli"),
    ("materials.density_method", ("ideal-gas", "incompressible-ideal-gas", "boussinesq"), "değişken yoğunluk"),
    ("materials.viscosity_method", ("sutherland",), "Sutherland viskozitesi"),
    ("cell_zones.material", None, "birden çok malzemeli bölge"),
    ("boundaries.zone_type", ("pressure-inlet", "cyclic", "wedge", "constraint"),
     "basınç girişi, periyodik/kama/kısıt yamaları"),
    ("boundaries.shear", ("zero-shear",), "kaymalı (zero-shear) duvar"),
    ("init.patches", None, "bölgesel başlatma (Patch / setFields)"),
    ("init.method", ("hybrid",), "hibrit başlatma (potentialFoam - OpenFOAM aracı)"),
]

# Desteklenenler (bilgi; F3 sözleşmesi): pressure-based steady; enerji (sabit özellik); laminer, k-omega SST,
# standart ve realizable k-epsilon; near_wall standard/spalding/low-re (SST), standard/spalding/enhanced (k-epsilon); sabit yoğunluk/viskozite; tek bölge energy_source; duvar no-slip/moving,
# ısıl heat-flux/temperature/convection; velocity-inlet, mass-flow-inlet, pressure-outlet, symmetry, empty;
# turb_spec length-scale/hydraulic-diameter/viscosity-ratio/values; momentum first/second-order upwind;
# kalıntı ölçütleri; standart başlatma; yüzey/hacim/kuvvet raporları.
SUPPORTED_MOMENTUM = ("first-order-upwind", "second-order-upwind")


def unsupported_values(path: str) -> tuple:
    for p, vals, _why in UNSUPPORTED:
        if p == path:
            return vals or ()
    return ()


def is_supported(path: str, value) -> bool:
    return value not in unsupported_values(path)


# --------------------------------------------------------------------------------------------- arayüz eşlemesi
# Sınıf adı -> {öznitelik: değerler}. Öznitelik bir QComboBox ise öğe verisi (data) değerlere uyan öğeler
# seçilemez yapılır; bir {anahtar: QRadioButton} sözlüğü ise ilgili düğmeler kapatılır; "*" bir QWidget'ın
# tamamını kapatır.
WIDGET_RULES: dict[str, dict[str, tuple]] = {
    "GeneralPage": {"t_db": ("*",), "time_t": ("*",)},
    "ViscousDialog": {"radios": unsupported_values("models.viscous.model"),
                      "kw": unsupported_values("models.viscous.kw_variant"),
                      "ke": ("standard", "rng", "realizable"),
                      "les": ("smagorinsky", "wale", "k-equation"),
                      "nw": unsupported_values("models.viscous.near_wall")},
    "MaterialDialog": {"dens_method": unsupported_values("materials.density_method"),
                       "mu_method": unsupported_values("materials.viscosity_method")},
    "BoundaryDialog": {"shear": unsupported_values("boundaries.shear")},
    "BoundariesPage": {"type": unsupported_values("boundaries.zone_type")},
    "MethodsPage": {"mom": ("quick", "bounded-central", "central")},   # SPATIAL - SUPPORTED_MOMENTUM
    "InitializationPage": {"hyb": ("*",)},
}

# Model listesinde (Physics > Models) gri gösterilecek ve açılmayacak modeller
UNSUPPORTED_MODELS = ("species", "dpm", "ignition")

# OpenFOAM aracı gerektiren ribbon düğmeleri / menü eylemleri (metinleriyle). OSCAR Private kopyasında kapalıdır.
OPENFOAM_ONLY_BUTTONS = {
    "Domain": ("Check", "Quality", "Scale...", "Transform...", "Renumber", "Box Mesh..."),
    "Physics": ("Species...", "Discrete Phase...", "FGM...", "Calculate FGM", "Calculate PDF Table",
                "FGM + PDF", "Import PDF Table...", "Display FGM...", "Display PDF Table...",
                "Spark Ignition...", "Injections...", "Display Injection"),
    "Solution": ("Hybrid", "Patch..."),
    "Results": ("Particles...", "Reconstruct Case", "VTK"),
    "Parallel": ("decomposePar",),
    "Help": ("OSCAR Apps",),
}
OPENFOAM_ONLY_ACTIONS = ("Generate Box / Channel Mesh...", "VTK (foamToVTK)", "MSH mesh")
# Mesh içe aktarma: yalnız hazır polyMesh klasörü (Python ile kopyalanır) desteklenir.
SUPPORTED_MESH_IMPORT = ("openfoam",)
# Genel sayfadaki (General > Mesh) OpenFOAM aracı isteyen düğmeler
OPENFOAM_ONLY_PAGE_BUTTONS = ("Scale...", "Check", "Report Quality")


# --------------------------------------------------------------------------------------------- Qt uygulaması
def _disable(widget, tip: str = UNSUPPORTED_TIP):
    widget.setEnabled(False)
    widget.setToolTip(tip)


def disable_combo_items(combo, values, tip: str = UNSUPPORTED_TIP) -> list:
    """QComboBox öğelerinden verisi `values` içinde olanları seçilemez yapar (gri + araç ipucu)."""
    from PySide6.QtCore import Qt
    hit = []
    model = combo.model()
    for i in range(combo.count()):
        if combo.itemData(i) in values:
            item = model.item(i) if hasattr(model, "item") else None
            if item is not None:
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled & ~Qt.ItemIsSelectable)
            combo.setItemData(i, tip, Qt.ToolTipRole)
            hit.append(combo.itemData(i))
    return hit


def combo_item_enabled(combo, value) -> bool:
    from PySide6.QtCore import Qt
    i = combo.findData(value)
    if i < 0:
        return False
    item = combo.model().item(i)
    return bool(item.flags() & Qt.ItemIsEnabled)


def _apply_rule(obj, attr: str, values: tuple):
    from PySide6.QtWidgets import QComboBox, QWidget
    w = getattr(obj, attr, None)
    if w is None:
        return
    if isinstance(w, QComboBox):
        disable_combo_items(w, values)
    elif isinstance(w, dict):
        for key, btn in w.items():
            if key in values:
                _disable(btn)
    elif isinstance(w, QWidget) and "*" in values:
        _disable(w)


_NAMED = ("GeneralPage", "RunPage", "ModelsPage", "InitializationPage", "CellZoneDialog", "LauncherDialog",
          "PreferencesDialog")


def apply_policy(obj, mw=None) -> None:
    """Bir FoamStudio sayfasına / iletişim kutusuna OSCAR Private yetenek profilini uygular (yinelenebilir)."""
    names = [k.__name__ for k in type(obj).__mro__]
    name = next((n for n in names if n in _NAMED), names[0])
    for klass in type(obj).__mro__:
        rules = WIDGET_RULES.get(klass.__name__)
        if rules:
            for attr, vals in rules.items():
                _apply_rule(obj, attr, vals)
            break
    model = getattr(mw, "model", None) if mw is not None else None
    if name == "GeneralPage":
        grav = getattr(obj, "grav", None)
        if grav is not None and model is not None:
            if model.models.energy:
                grav.setEnabled(False)
                grav.setToolTip(UNSUPPORTED_TIP + " (enerji açıkken yerçekimi)")
            else:
                grav.setEnabled(True)
                grav.setToolTip("")
        lbl = getattr(obj, "app_lbl", None)
        if lbl is not None:
            lbl.setText("OSCAR Private application: <b>oscar_private</b>  (pressure-based, steady, SIMPLE)")
        from PySide6.QtWidgets import QPushButton
        for b in obj.findChildren(QPushButton):
            if b.text() in OPENFOAM_ONLY_PAGE_BUTTONS:
                _disable(b, NEEDS_OPENFOAM_TIP)
    elif name == "RunPage":
        info = getattr(obj, "info", None)
        if info is not None:
            info.setText(re.sub(r"OSCAR application: <b>[^<]*</b>",
                                "OSCAR Private application: <b>oscar_private</b>", info.text()))
    elif name == "ModelsPage":
        from PySide6.QtCore import Qt
        lst = getattr(obj, "list", None)
        for i in range(lst.count() if lst is not None else 0):
            it = lst.item(i)
            if it.data(Qt.UserRole) in UNSUPPORTED_MODELS:
                it.setForeground(Qt.gray)
                it.setToolTip(UNSUPPORTED_TIP)
    elif name == "InitializationPage":
        from PySide6.QtWidgets import QPushButton
        for b in obj.findChildren(QPushButton):
            if b.text().startswith("Patch"):
                _disable(b)
    elif name == "CellZoneDialog" and model is not None:
        # tek malzeme: diğer bölgelerin kullandığı malzemeden farklı malzeme seçilemez
        zone = getattr(obj, "z", None)
        others = {z.material for z in model.cell_zones if zone is None or z.name != zone.name}
        if len(others) == 1 and getattr(obj, "mat", None) is not None:
            keep = next(iter(others))
            vals = tuple(obj.mat.itemData(i) for i in range(obj.mat.count()) if obj.mat.itemData(i) != keep)
            disable_combo_items(obj.mat, vals, UNSUPPORTED_TIP + " (birden çok malzemeli bölge)")
    elif name == "LauncherDialog":
        _hide_form_row(getattr(obj, "foam", None))
        _hide_form_row(getattr(obj, "foam_info", None))
    elif name == "PreferencesDialog":
        foam = getattr(obj, "foam", None)
        if foam is not None and foam.parentWidget() is not None:
            foam.parentWidget().setVisible(False)    # "OSCAR" (OpenFOAM kurulum klasörü) grubu


def _hide_form_row(w):
    if w is None:
        return
    from PySide6.QtWidgets import QFormLayout
    p = w.parentWidget()
    lay = p.layout() if p is not None else None
    while lay is not None and not isinstance(lay, QFormLayout):
        p = p.parentWidget() if p is not None else None
        lay = p.layout() if p is not None else None
    if isinstance(lay, QFormLayout):
        lab = lay.labelForField(w)
        if lab is not None:
            lab.setVisible(False)
    w.setVisible(False)


def apply_ribbon_policy(mw) -> list[str]:
    """OpenFOAM aracı gerektiren ribbon düğmelerini ve menü eylemlerini kapatır. Kapatılanların listesini döndürür."""
    from PySide6.QtWidgets import QToolButton, QMenu
    done = []
    rb = getattr(mw, "ribbon", None)
    if rb is not None:
        wanted = {t for texts in OPENFOAM_ONLY_BUTTONS.values() for t in texts}
        for b in rb.findChildren(QToolButton):
            if b.text() in wanted:
                _disable(b, NEEDS_OPENFOAM_TIP)
                done.append(b.text())
    menus = [m for m in (getattr(mw, "file_menu", None),) if m is not None]
    seen = set()
    while menus:
        m = menus.pop()
        if id(m) in seen:
            continue
        seen.add(id(m))
        for a in m.actions():
            if a.menu() is not None:
                menus.append(a.menu())
            elif a.text() in OPENFOAM_ONLY_ACTIONS:
                a.setEnabled(False)
                a.setToolTip(NEEDS_OPENFOAM_TIP)
                done.append(a.text())
    mm = getattr(mw, "mesh_import_menu", None)
    if mm is not None:
        mm.setToolTipsVisible(True)
        try:
            from ..ui.mainwindow import MESH_FORMATS
        except Exception:  # noqa: BLE001
            MESH_FORMATS = []
        labels = {label: key for key, label, _ in MESH_FORMATS}
        for a in mm.actions():
            key = labels.get(a.text())
            if key is not None and key not in SUPPORTED_MESH_IMPORT:
                a.setEnabled(False)
                a.setToolTip(NEEDS_OPENFOAM_TIP)
                done.append(a.text())
    fm = getattr(mw, "file_menu", None)
    if fm is not None:
        fm.setToolTipsVisible(True)
    return done
