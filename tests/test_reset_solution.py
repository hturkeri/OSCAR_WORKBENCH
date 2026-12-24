"""Initialize / Reset: önce "sonuçlar silinecek" onayı; onayda çözüm klasörleri, iterasyon sayısı, grafikler,
canlı görünüm, çözücü logları ve konsol sıfırlanır. Hayır denirse hiçbir şey silinmez."""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from test_live_all_fields import _Settings, _fs, app  # noqa: E402,F401


def _case(tmp_path):
    case = tmp_path / "case"
    (case / "processor0" / "0.003").mkdir(parents=True)
    (case / "processor0" / "0.003" / "U").write_text("u")
    (case / "0").mkdir()
    (case / "0" / "U").write_text("u0")
    for n in ("log.simpleSprayFGMFOAM", "log.decomposePar", "foamstudio_residuals.json",
              "foamstudio_session.json", "foamstudio_live.npz"):
        (case / n).write_text("x")
    return case


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_reset_asks_then_clears_everything(app, comp, monkeypatch, tmp_path):
    _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    case = _case(tmp_path)
    asked = []
    answer = [mw.QMessageBox.Yes]
    monkeypatch.setattr(mw.QMessageBox, "question",
                        staticmethod(lambda *a, **k: asked.append(a[2]) or answer[0]))
    for name in ("warning", "information", "critical"):
        monkeypatch.setattr(mw.QMessageBox, name, staticmethod(lambda *a, **k: mw.QMessageBox.Ok))
    w = mw.MainWindow(_Settings(), None)
    w._session_timer.stop()
    monkeypatch.setattr(w, "reload_graphics", lambda *a, **kw: None)
    monkeypatch.setattr(w, "_save_session", lambda *a, **kw: None)
    w.open_case(case)
    w.model.iteration_count = 775
    w.residual_history = [{"i": 775, "r": {"p": 1e-3}}]
    w.console.write("old solver line")
    import test_live_all_fields as t
    lf = sys.modules["foamstudio.core.live_fields"]
    w.dialog_state["live"] = {"key": "*", "picked": False}
    w._livefield_arm = True
    w._livefield_frame(t._frame(lf))
    assert w.graphics.live_active
    asked.clear()
    answer[0] = mw.QMessageBox.No

    assert w.reset_solution() is False                       # Hayır: hiçbir şey silinmez
    assert (case / "processor0").is_dir() and (case / "log.simpleSprayFGMFOAM").is_file()
    assert w.model.iteration_count == 775
    assert "will be deleted" in asked[0] and "775" in asked[0]

    answer[0] = mw.QMessageBox.Yes
    assert w.reset_solution() is True
    assert not (case / "processor0").exists()
    assert not list(case.glob("log.*"))
    for n in ("foamstudio_residuals.json", "foamstudio_session.json", "foamstudio_live.npz"):
        assert not (case / n).exists()
    assert (case / "0" / "U").is_file()                        # başlangıç alanları kalır
    assert w.model.iteration_count == 0 and w.residual_history == []
    assert not w.graphics.live_active and w.graphics._live_frame is None   # eski canlı görüntü gitti
    assert w.console.session_lines() == [] or all("old solver line" not in t for t, _ in w.console.session_lines())
    assert "old solver line" not in w.console.text.toPlainText()

    asked.clear()
    assert w.reset_solution() is True and asked == []          # silinecek sonuç yoksa sormaz
    w.dirty = False
    w.deleteLater()
