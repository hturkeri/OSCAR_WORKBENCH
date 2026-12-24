"""Canlı alan iletişim kutusu: işaretlenen alan gösterime geçer, gösterim değişikliği çözücüye sormadan yeniden çizilir."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

from workbench.app import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def app():
    return create_app([])


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_ticked_field_becomes_display_and_redraws(app, comp, monkeypatch):
    gui = ROOT / "bilesenler" / comp / "GUI"
    monkeypatch.syspath_prepend(str(gui))
    for name in [m for m in sys.modules if m == "foamstudio" or m.startswith("foamstudio.")]:
        monkeypatch.delitem(sys.modules, name)
    from foamstudio.ui.live_view import LiveFieldDialog

    live = SimpleNamespace(enabled=True, interval=10, show=True, fields=["U"], surfaces=[], display="U")
    dlg = LiveFieldDialog(live, ["U", "p", "T", "Zmean"], ["inlet"], {"key": "U", "picked": True})
    got = []
    dlg.redraw.connect(got.append)
    assert dlg.quantity.currentData() == "U"
    item = next(dlg.fields.item(i) for i in range(dlg.fields.count()) if dlg.fields.item(i).text() == "T")
    item.setCheckState(Qt.Checked)
    assert dlg.quantity.currentData() == "T"
    assert got and got[-1]["key"] == "T"
    got.clear()
    dlg.quantity.setCurrentIndex(dlg.quantity.findData("U"))   # U magnitude
    assert got and got[-1]["key"] == "U"
    dlg.close()
