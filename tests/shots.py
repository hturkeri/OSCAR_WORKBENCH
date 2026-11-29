"""Örnek proje kurup arayüz ekran görüntülerini docs/shots/ altına alır (offscreen).

    QT_QPA_PLATFORM=offscreen python tests/shots.py

A: Akış Analizi; B: A3'ü (Kurulum; dolayısıyla A1 Geometri ve A2 Ağ da) paylaşan ikinci Akış Analizi; C: Dış Veri → D: Ağ (polyMesher);
E: DOE (Parametre Kümesi'ne bağlı); A1/A2/A3 girdileri ve A5/B5 çıktıları parametre olarak açığa çıkmış.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MTAGWB_SETTINGS", str(Path(tempfile.gettempdir()) / "mtagwb_shots_settings.json"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.engines import default_registry  # noqa: E402

OUT = ROOT / "docs" / "shots"


def build(win):
    c = win.controller
    p = c.project
    sc = win.scene
    A = c.add_system("fluid_flow", (40, 40))
    c.rename_system(A.id, "Boru akışı")
    c.set_cell_settings("A1", {"pcad": "boru.pcad"})
    sc.rebuild()
    # B: A3 (Kurulum) hücresinin üzerine bırak -> A1..A3 paylaşımı
    sc.show_drop_targets("fluid_flow")
    sc.drop_template("fluid_flow", sc._cell_item_for("A3").sceneBoundingRect().center())
    c.rename_system("B", "Boru akışı — yüksek hız")
    # C: Dış Veri, D: Ağ (C1'den veri aktarımı)
    step = p.user_files_dir() / "kanal.step"
    step.write_text("ISO-10303-21;\nEND-ISO-10303-21;\n", encoding="utf-8")
    Cs = c.add_system("external_data", (40, 330))
    c.set_cell_settings(Cs.cells[0], {"path": str(step)})
    sc.rebuild()
    c.add_system("mesh", (340, 330), transfer_from=Cs.cells[0])
    c.rename_system("D", "Kanal ağı")
    # parametreler
    c.expose_parameter("A1", "D", "Çap D", 50.0, "mm")
    c.expose_parameter("A1", "L", "Uzunluk L", 100.0, "mm")
    c.expose_parameter("A2", "maxSize", "Ağ boyutu", 2.0, "mm")
    c.expose_parameter("A3", "boundaries.inlet.velocity", "Giriş hızı", 8.0, "m/s")
    c.expose_parameter("A5", "pressure_drop", "Basınç düşümü", 0.0, "Pa", direction="output")
    c.expose_parameter("B5", "pressure_drop", "Basınç düşümü (B)", 0.0, "Pa", direction="output")
    c.add_derived_parameter("D/L oranı", "P1/P2")
    # E: DOE
    sc.rebuild()
    c.add_system("doe", (0, 0))
    sc.rebuild()
    sc.auto_layout()
    doe_uid = [u for u, x in p.cells.items() if str(x.type) == "doe"][0]
    c.set_cell_settings(doe_uid, {"method": "full_factorial", "ranges": {"P1": [40, 60]}, "levels": 3,
                                  "run": True})
    from workbench.core import dx
    dx.generate_doe(p, doe_uid)
    return doe_uid


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    app = create_app([])
    from workbench.ui.mainwindow import MainWindow
    win = MainWindow(engines=default_registry(fake=True))
    win.confirm = False
    win.resize(1500, 920)
    win.show()
    doe_uid = build(win)
    c = win.controller
    app.processEvents()
    c.update_project()
    c.wait(60000)
    app.processEvents()
    win.view.zoom_fit()
    win.scene.select_cell("A3")
    app.processEvents()
    win.grab().save(str(OUT / "01_ana_pencere.png"))
    win.view.grab().save(str(OUT / "02_sema.png"))
    # bırakma hedefleri (Akış Analizi sürükleniyor, A2 Paylaş hedefi üzerinde)
    sc = win.scene
    sc.clearSelection()
    sc.show_drop_targets("fluid_flow")
    target = sc._cell_item_for("A2").sceneBoundingRect().center() + QPointF(-30, 0)
    sc.hover_drop("fluid_flow", target)
    app.processEvents()
    win.view.grab().save(str(OUT / "03_birakma_hedefi_paylas.png"))
    r = sc._cell_item_for("A4").sceneBoundingRect()
    sc.hover_drop("fluid_flow", QPointF(r.right() + 30, r.center().y()))
    app.processEvents()
    win.view.grab().save(str(OUT / "04_birakma_hedefi_aktar.png"))
    sc.clear_drop_targets()
    # hücreden hücreye bağlantı sürükleme (A5 -> B5 karşılaştırma)
    a = sc._cell_item_for("A5")
    sc.begin_link_drag("A5", a.right_anchor())
    sc.update_link_drag(sc._cell_item_for("B5").sceneBoundingRect().center())
    app.processEvents()
    win.view.grab().save(str(OUT / "05_hucreden_hucreye.png"))
    sc.cancel_link_drag()
    # parametreler / DP
    pv = win.open_parameters()
    c.dp_op("DP", "add_design_point", {"P1": 45.0})
    app.processEvents()
    win.grab().save(str(OUT / "06_parametreler_dp.png"))
    # DOE görünümü
    win.open_dx_view(doe_uid)
    app.processEvents()
    win.grab().save(str(OUT / "07_doe.png"))
    # optimizasyon
    win.tabs.setCurrentIndex(0)
    c.add_system("direct_opt", (0, 0))
    sc.auto_layout()
    opt_uid = [u for u, x in c.project.cells.items() if str(x.type) == "optimization"][0]
    c.set_cell_settings(opt_uid, {"objective": "P5", "goal": "min", "variables": {"P1": [40, 60]},
                                  "method": "nelder-mead-py", "max_evals": 14, "x0": {"P1": 42}})
    c.update_cell(opt_uid)
    c.wait(120000)
    app.processEvents()
    win.open_dx_view(opt_uid)
    app.processEvents()
    win.grab().save(str(OUT / "08_optimizasyon.png"))
    win.tabs.setCurrentIndex(0)
    win.view.zoom_fit()
    app.processEvents()
    win.view.grab().save(str(OUT / "09_sema_dx.png"))
    m = win.scene.cell_menu("A2")
    m.adjustSize()
    m.grab().save(str(OUT / "10_hucre_sag_tik.png"))
    sub = [a.menu() for a in m.actions() if a.menu() is not None][0]
    sub.adjustSize()
    sub.grab().save(str(OUT / "11_yeni_sisteme_veri_aktar.png"))
    print("\n".join(str(x) for x in sorted(OUT.glob("*.png"))))
    win.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
