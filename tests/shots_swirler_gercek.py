"""Gerçek koşumdan kaydedilmiş Swirler Designer projesinin ekran görüntüleri (offscreen).

    QT_QPA_PLATFORM=offscreen python tests/shots_swirler_gercek.py <proje.wbpj>
Çıktı: docs/shots/swirler_gercek_{sema,parametreler,ozellikler}.png
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MTAGWB_NO_SYNC", "1")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QAbstractItemView  # noqa: E402

from workbench.app import create_app  # noqa: E402
from workbench.engines import default_registry  # noqa: E402

OUT = ROOT / "docs" / "shots"


def main(path: str) -> int:
    app = create_app([])
    from workbench.ui.mainwindow import MainWindow
    win = MainWindow(engines=default_registry(fake=False))
    win.confirm = False
    win.resize(1600, 950)
    win.show()
    win.resizeDocks([win.dock_toolbox, win.dock_props], [220, 480], Qt.Horizontal)
    c = win.controller
    win.open_project(path)
    app.processEvents()
    sc = win.scene
    sc.rebuild()
    win.view.zoom_fit()
    swr = next(s for s in c.project.systems.values() if s.template_id == "swirler_designer")
    sc.select_cell(swr.cells[0])
    tree = win.toolbox.tree
    tree.setCurrentItem(tree.item_for("swirler_designer"))
    app.processEvents()
    win.grab().save(str(OUT / "swirler_gercek_ozellikler.png"))
    sc.select_cell(next(s for s in c.project.systems.values() if s.template_id != "swirler_designer").cells[0])
    app.processEvents()
    win.grab().save(str(OUT / "swirler_gercek_sema.png"))
    win.dock_messages.hide()
    win.dock_progress.hide()
    pv = win.open_parameters()
    app.processEvents()
    t = pv.table
    for r in range(t.rowCount()):
        it = t.item(r, 1)
        if it is not None and it.text().startswith("İster:"):
            t.scrollToItem(t.item(min(t.rowCount() - 1, r + 17), 1), QAbstractItemView.PositionAtTop)
            break
    sc.select_cell(swr.cells[0])
    app.processEvents()
    win.grab().save(str(OUT / "swirler_gercek_parametreler.png"))
    win.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
