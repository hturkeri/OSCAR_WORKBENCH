"""Canlı alan: işaretli tüm alanlar (U, T, p, Zmean) yan yana, düzgün (bantsız) renkle çizilir."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from workbench.app import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def app():
    return create_app([])


def _fs(monkeypatch, comp):
    monkeypatch.syspath_prepend(str(ROOT / "bilesenler" / comp / "GUI"))
    for name in [m for m in sys.modules if m == "foamstudio" or m.startswith("foamstudio.")]:
        monkeypatch.delitem(sys.modules, name)
    from foamstudio.core import live_fields
    from foamstudio.ui import graphics
    return live_fields, graphics


def _frame(lf, nx=40, ny=10, t=1):
    """z=0 düzleminde 0.4 m x 0.1 m kesit, dört alan."""
    xs, ys = np.linspace(0, 0.4, nx + 1), np.linspace(0, 0.1, ny + 1)
    pts = np.array([[x, y, 0.0] for y in ys for x in xs], np.float32)
    faces, cx = [], []
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            faces += [4, a, a + 1, a + nx + 2, a + nx + 1]
            cx.append(((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2))
    cx = np.array(cx)
    fields = {"U": np.stack([30 * cx[:, 1] / 0.1 * t, 0 * cx[:, 0], 0 * cx[:, 0]], 1),
              "T": 300 + 1800 * cx[:, 0] / 0.4, "p": 1e5 - 50 * cx[:, 0], "Zmean": cx[:, 1] * 5}
    surf = lf.LiveSurface("live_plane", pts, np.array(faces, np.int32), len(cx),
                          {k: np.asarray(v, np.float32) for k, v in fields.items()})
    return lf.LiveFrame(time_index=t, time=float(t), gen=1, surfaces={"live_plane": surf})


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_all_checked_fields_drawn_side_by_side(app, comp, monkeypatch, tmp_path):
    lf, g = _fs(monkeypatch, comp)
    view = g.GraphicsView()
    view.resize(1200, 800)
    assert view.show_live(_frame(lf), key=g.LIVE_ALL)
    assert view.current[0] == "live" and view.current[1]["key"] == g.LIVE_ALL
    assert view.current[1]["banded"] is False                       # düzgün renk varsayılan
    assert {k for k, _ in view._live_items} == {"U", "T", "p", "Zmean"}
    ranges = {k: tuple(a.mapper.scalar_range) for (k, _), (_, _, a) in view._live_items.items()}
    assert ranges["T"][0] == pytest.approx(305, abs=30) and ranges["T"][1] > 2000
    assert ranges["p"][1] <= 1e5
    # her alan kendi kopyasında: kesitler üst üste binmez
    ys = sorted(float(np.asarray(c.points)[:, 1].mean()) for c, _, _ in view._live_items.values())
    assert min(np.diff(ys)) > 0.1
    # sonraki kare yalnız değerleri günceller
    actors = {k: a for k, (_, _, a) in view._live_items.items()}
    f2 = _frame(lf, t=2)
    f2.geometry_changed = False
    assert view.show_live(f2, key=g.LIVE_ALL)
    assert {k: a for k, (_, _, a) in view._live_items.items()} == actors
    assert view._live_items[("U", "live_plane")][2].mapper.scalar_range[1] > ranges["U"][1]
    if os.environ.get("LIVE_SHOT"):
        try:
            view.plotter.screenshot(os.environ["LIVE_SHOT"] + f"_{comp}.png")
        except Exception as exc:  # noqa: BLE001 - görüntü yalnız elle bakmak için
            print("ekran görüntüsü alınamadı:", exc)
    view.plotter.close()


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_dialog_defaults_to_all_fields_and_smooth(app, comp, monkeypatch):
    _fs(monkeypatch, comp)
    from types import SimpleNamespace
    from foamstudio.ui.live_view import LiveFieldDialog
    live = SimpleNamespace(enabled=True, interval=10, show=True, surfaces=[], display="U",
                           fields=["U", "T", "p", "Zmean"])
    dlg = LiveFieldDialog(live, ["U", "T", "p", "Zmean"], [], {"key": "U"})   # eski kayıt: yalnız hız
    draw = dlg.params()["draw"]
    assert draw["key"] == "*" and draw["picked"] is False and draw["banded"] is False
    dlg.quantity.setCurrentIndex(dlg.quantity.findData("T"))
    assert dlg.params()["draw"]["key"] == "T" and dlg.params()["draw"]["picked"] is True
    dlg.close()


class _Settings:
    def __init__(self):
        self.d = {}

    def get(self, key, default=None, typ=None):
        return self.d.get(key, default)

    def set(self, key, value):
        self.d[key] = value

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_each_live_field_gets_its_own_tab(app, comp, monkeypatch):
    lf, g = _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    w = mw.MainWindow(_Settings(), None)
    w._session_timer.stop()
    w.dialog_state["live"] = {"key": "*", "picked": False, "cmap": "jet", "levels": 20,
                              "node_values": True, "banded": False, "auto_range": True}
    w._livefield_arm = True
    w._livefield_frame(_frame(lf))
    titles = [w.gtabs.tabText(i) for i in range(w.gtabs.count())]
    assert titles[:2] == ["Graphics", "Scaled Residuals"]
    assert [t for t in titles if t.startswith("Live ")] == ["Live U", "Live T", "Live p", "Live Zmean"]
    # sekmeye geçince o alan kendi sekmesinde çizilir
    w.gtabs.setCurrentWidget(w.live_tabs["T"])
    tab = w.live_tabs["T"]
    assert tab.current[0] == "live" and tab.current[1]["key"] == "T"
    assert tab._live_items and tab.current[1]["banded"] is False
    # gizli sekmeler sonraki karede çizilmez; görünür olan güncellenir
    assert not w.live_tabs["p"]._live_items
    f2 = _frame(lf, t=2)
    f2.geometry_changed = False
    w._livefield_frame(f2)
    assert "iteration" in str(tab.current) or tab._live_items
    # kullanıcı kapattığı sekme yeni karede geri açılmaz
    w._close_tab(w.gtabs.indexOf(w.live_tabs["p"]))
    w._livefield_frame(_frame(lf, t=3))
    assert "p" not in w.live_tabs and "U" in w.live_tabs
    w.close()


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_live_frame_file_roundtrip(app, comp, monkeypatch, tmp_path):
    lf, _ = _fs(monkeypatch, comp)
    f = _frame(lf, t=300)
    lf.save_frame(f, tmp_path / "live.npz")
    g = lf.load_frame(tmp_path / "live.npz")
    assert g.time_index == 300 and list(g.surfaces) == ["live_plane"]
    s0, s1 = f.surfaces["live_plane"], g.surfaces["live_plane"]
    assert s1.n_faces == s0.n_faces and np.array_equal(s1.faces, s0.faces)
    assert set(s1.fields) == {"U", "T", "p", "Zmean"} and np.allclose(s1.fields["T"], s0.fields["T"])
    assert lf.load_frame(tmp_path / "yok.npz") is None


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_live_view_and_tabs_come_back_after_reopen(app, comp, monkeypatch, tmp_path):
    """Koşu, Write Case, kapat, Workbench'ten yeniden aç: son canlı görünüm ve alan sekmeleri aynen gelir."""
    lf, _ = _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    case = tmp_path / "case"
    case.mkdir()
    w1 = mw.MainWindow(_Settings(), None)
    w1._session_timer.stop()
    w1.open_case(case)
    w1.dialog_state["live"] = {"key": "*", "picked": False, "cmap": "jet", "levels": 20,
                               "node_values": True, "banded": False, "auto_range": True}
    w1._livefield_arm = True
    w1._livefield_frame(_frame(lf, t=300))
    w1.gtabs.setCurrentWidget(w1.live_tabs["T"])
    w1._save_session()
    assert (case / mw.LIVE_FRAME_FILE).is_file()
    w1.close()

    w2 = mw.MainWindow(_Settings(), None)
    w2._session_timer.stop()
    w2.open_case(case)
    assert w2.graphics.live_active and w2.graphics._live_items
    assert list(w2.live_tabs) == ["U", "T", "p", "Zmean"]
    assert w2.gtabs.currentWidget() is w2.live_tabs["T"]
    assert w2.live_tabs["T"].current[1]["key"] == "T"
    w2.close()


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_results_without_saved_display_are_loaded(app, comp, monkeypatch, tmp_path):
    _fs(monkeypatch, comp)
    from foamstudio.ui import mainwindow as mw
    case = tmp_path / "case"
    (case / "processor0" / "0.003").mkdir(parents=True)
    (case / "processor0" / "0.003" / "U").write_text("u")
    w = mw.MainWindow(_Settings(), None)
    w._session_timer.stop()
    calls = []
    monkeypatch.setattr(w, "reload_graphics", lambda **kw: calls.append(kw))
    w.open_case(case)
    assert len(calls) == 1 and calls[0]["then"] == w._default_result_view
    w.close()


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_write_data_saves_solution_and_window_state(app, comp, monkeypatch, tmp_path):
    """File > Write Data: çözüm zamanı, konsol, grafikler ve canlı görünüm kaydedilir; yeniden açınca aynen gelir."""
    lf, _ = _fs(monkeypatch, comp)
    import json
    from foamstudio.ui import mainwindow as mw
    case = tmp_path / "case"
    (case / "processor0" / "0.003").mkdir(parents=True)
    (case / "processor0" / "0.003" / "T").write_text("t")
    (case / "processor0" / "0.003" / "U").write_text("u")
    w1 = mw.MainWindow(_Settings(), None)
    w1._session_timer.stop()
    monkeypatch.setattr(w1, "reload_graphics", lambda **kw: None)
    w1.open_case(case)
    w1.dialog_state["live"] = {"key": "*", "picked": False, "cmap": "jet", "levels": 20,
                               "node_values": True, "banded": False, "auto_range": True}
    w1._livefield_arm = True
    w1._livefield_frame(_frame(lf, t=300))
    w1.console.write("   300  1.0e-03  2.0e-04")
    assert w1.write_data()
    state = json.loads((case / mw.SESSION_FILE).read_text(encoding="utf-8"))
    assert state["data"]["time"] == pytest.approx(0.003) and state["data"]["where"] == "processor folders"
    assert ["   300  1.0e-03  2.0e-04", None] in state["console"]
    assert (case / mw.LIVE_FRAME_FILE).is_file()
    w1.close()

    w2 = mw.MainWindow(_Settings(), None)
    w2._session_timer.stop()
    w2.open_case(case)
    w2.console._flush()
    assert "300  1.0e-03  2.0e-04" in w2.console.text.toPlainText()
    assert w2.graphics.live_active and list(w2.live_tabs) == ["U", "T", "p", "Zmean"]
    w2.close()
