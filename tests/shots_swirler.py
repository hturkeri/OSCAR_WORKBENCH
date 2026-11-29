"""Tasarım Araçları ▸ Swirler Designer ekran görüntüleri (offscreen) -> docs/shots/swirler_designer_*.png

    QT_QPA_PLATFORM=offscreen python tests/shots_swirler.py

Gerçek köprü (bilesenler/swirler/tools/wb_bridge.py) ve cadquery-ocp varsa Swirler hücresi gerçek motorla, diğer
hücreler sahte motorlarla güncellenir; yoksa tümü sahte.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MTAGWB_SETTINGS", str(Path(tempfile.gettempdir()) / "mtagwb_shots_swr_settings.json"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QAbstractItemView  # noqa: E402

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
    if (Path(st.swirler_dir) / "tools" / "wb_bridge.py").is_file() and sd.has_ocp():
        reg.register(sd.SwirlerDesignEngine(st), "swirler", "swirler_designer")
    win = MainWindow(engines=reg, settings=st)
    win.confirm = False
    win.resize(1500, 900)
    win.show()
    c = win.controller
    sc = win.scene
    ff = c.add_system("fluid_flow", (380, 40))
    c.rename_system(ff.id, "Swirler soğuk akış")
    sc.rebuild()
    app.processEvents()
    win.view.reset_zoom()
    win.view.centerOn(sc._cell_item_for("A1").sceneBoundingRect().center() + QPointF(120, 60))
    app.processEvents()
    # sürükleme anı: Swirler Designer, A1 Geometri üzerinde ("Geometriyi buradan al")
    sc.show_drop_targets("swirler_designer")
    sc.hover_drop("swirler_designer", sc._cell_item_for("A1").sceneBoundingRect().center() + QPointF(10, 0))
    app.processEvents()
    win.view.grab().save(str(OUT / "swirler_designer_birakma.png"))
    sc.drop_template("swirler_designer", sc._cell_item_for("A1").sceneBoundingRect().center())
    app.processEvents()
    c.update_project()
    c.wait(300000)
    app.processEvents()
    sc.rebuild()
    win.view.zoom_fit()
    swr = next(s for s in c.project.systems.values() if s.template_id == "swirler_designer")
    sc.select_cell(swr.cells[0])
    tree = win.toolbox.tree
    tree.setCurrentItem(tree.item_for("swirler_designer"))
    app.processEvents()
    win.grab().save(str(OUT / "swirler_designer_sema.png"))
    win.dock_messages.hide()
    win.dock_progress.hide()
    pv = win.open_parameters()
    app.processEvents()
    # isterler ve sonuçlar görünsün: ilk "İster:" satırından biraz önceye kaydır
    t = pv.table
    for r in range(t.rowCount()):
        it = t.item(r, 1)
        if it is not None and it.text().startswith("İster:"):
            t.scrollToItem(t.item(max(0, r - 3), 1), QAbstractItemView.PositionAtTop)
            break
    win.scene.select_cell(swr.cells[0])
    app.processEvents()
    win.grab().save(str(OUT / "swirler_designer_parametreler.png"))
    print("\n".join(str(x) for x in sorted(OUT.glob("swirler_designer_*.png"))))
    print(c.project.summary())
    win.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
