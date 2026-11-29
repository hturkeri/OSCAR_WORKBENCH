"""İsterler sistemi ekran görüntüleri (offscreen) -> docs/shots/isterler_{sema,duzenleyici,opt_kart}.png

    QT_QPA_PLATFORM=offscreen python tests/shots_requirements.py

Gerçek köprü (bilesenler/swirler/tools/wb_bridge.py) ve cadquery-ocp varsa Swirler hücresi gerçek motorla, diğer
hücreler sahte motorlarla güncellenir; yoksa tümü sahte.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MTAGWB_SETTINGS", str(Path(tempfile.gettempdir()) / "mtagwb_shots_req_settings.json"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.core.settings import WorkbenchSettings  # noqa: E402
from workbench.engines import default_registry  # noqa: E402
from workbench.engines import swirler_design as sd  # noqa: E402

OUT = ROOT / "docs" / "shots"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    app = create_app([])
    from workbench.ui.mainwindow import MainWindow
    st = WorkbenchSettings(swirler_python=sys.executable)
    reg = default_registry(fake=True)
    real = (Path(st.swirler_dir) / "tools" / "wb_bridge.py").is_file() and sd.has_ocp()
    if real:
        reg.register(sd.SwirlerDesignEngine(st), "swirler", "swirler_designer")
    win = MainWindow(engines=reg, settings=st)
    win.confirm = False
    win.resize(1500, 900)
    win.show()
    c = win.controller
    c.open_reports = False
    sc = win.scene
    p = c.project
    ff = c.add_system("fluid_flow", (700, 40))
    c.rename_system(ff.id, "Swirler soğuk akış")
    sc.rebuild()
    app.processEvents()
    sc.drop_template("swirler_designer", sc._cell_item_for("A1").sceneBoundingRect().center())
    app.processEvents()
    sw = next(s for s in p.systems.values() if s.template_id == "swirler_designer")
    s1 = sw.cells[0]
    sc.rebuild()
    app.processEvents()
    sc.show_drop_targets("requirements")
    sc.drop_template("requirements", sc._cell_item_for(s1).sceneBoundingRect().center())
    app.processEvents()
    r1 = c.requirements_source(s1)
    recs = p.requirements(r1)
    od = next(r for r in recs if r["nicelik"] in ("D_max", "od_actual"))
    c.set_requirement(r1, od["id"], sinir=38.0 if real else 60.0, kaynak="Yanma odası tasarım raporu rev B §3.2",
                      gerekce="Liner kubbe açıklığı")
    md = next(r for r in p.requirements(r1) if r["nicelik"] in ("m_t", "mdot_actual"))
    c.set_requirement(r1, md["id"], kaynak="Motor çevrim analizi TN-114", gerekce="Kademe hava payı")
    c.set_requirement(r1, f"IST-{len(p.requirements(r1)) + 1:03d}", tanim="Donanım kütlesi", nicelik="m_hw",
                      tur="max", sinir=45.0, birim="g", kaynak="Ağırlık bütçesi (gelecekteki araç)")
    c.updater.update_cell(next(x.uid for x in p.cells.values() if x.type.value == "geometry"))
    app.processEvents()
    sc.rebuild()
    win.view.zoom_fit()
    sc.select_cell(r1)
    tree = win.toolbox.tree
    tree.setCurrentItem(tree.item_for("requirements"))
    app.processEvents()
    win.grab().save(str(OUT / "isterler_sema.png"))
    # düzenleyici
    win.dock_messages.hide()
    win.dock_progress.hide()
    win.dock_props.hide()
    v = win.open_requirements_view(r1)
    v.table.clearSelection()
    v.table.setCurrentCell(-1, -1)
    app.processEvents()
    win.grab().save(str(OUT / "isterler_duzenleyici.png"))
    # optimizasyon: isterler kısıt olarak (dış çap isteri yeniden 50 mm: uygunluk debi aralığına bağlı)
    c.set_requirement(r1, od["id"], sinir=50.0 if real else 70.0)
    o = c.add_system("direct_opt", (1000, 420)).cells[0]
    var = next(x for x in p.parameters.values() if x.owner == s1 and x.key == "sec_angle")
    objk = "m_t" if real else "mdot_actual"
    obj = next(x for x in p.parameters.values() if x.owner == s1 and x.key == objk)
    c.set_cell_settings(o, {"objective": obj.id, "goal": "max", "variables": {var.id: [50.0, 70.0]},
                            "method": "scan", "scan_levels": 5, "max_evals": 5})
    w = win.open_dx_view(o)
    c.update_cell(o)
    c.wait(600000)
    for _ in range(10):
        app.processEvents()
    c.dx_hub.flush_now()
    win.dock_props.show()
    w.show_monitor()
    w.monitor.refresh()
    app.processEvents()
    win.grab().save(str(OUT / "isterler_opt_kart.png"))
    print("\n".join(str(x) for x in sorted(OUT.glob("isterler_*.png"))))
    print(p.summary())
    print(p.cells[r1].message)
    win.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
