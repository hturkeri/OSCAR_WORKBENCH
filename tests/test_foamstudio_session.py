"""MiHAD CFD: pencere kapatılıp vaka yeniden açıldığında konsol, sayfa ve iletişim kutusu durumu geri gelir."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from workbench.app import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class _Settings:
    """Kullanıcının gerçek MiHAD CFD ayarlarına dokunmayan bellek içi ayarlar."""

    def __init__(self):
        self.d = {}

    def get(self, key, default=None, typ=None):
        return self.d.get(key, default)

    def set(self, key, value):
        self.d[key] = value

    def add_recent(self, path):
        self.d.setdefault("recent", []).append(path)

    def __getattr__(self, name):           # diğer yardımcılar: etkisiz
        return lambda *a, **k: None


@pytest.fixture(scope="module")
def app():
    return create_app([])


def _foamstudio(monkeypatch, comp):
    monkeypatch.syspath_prepend(str(ROOT / "bilesenler" / comp / "GUI"))
    for name in [m for m in sys.modules if m == "foamstudio" or m.startswith("foamstudio.")]:
        monkeypatch.delitem(sys.modules, name)
    from foamstudio.ui import mainwindow
    return mainwindow


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_console_page_and_dialogs_come_back(app, comp, monkeypatch, tmp_path):
    mw = _foamstudio(monkeypatch, comp)
    case = tmp_path / "case"
    case.mkdir()
    w1 = mw.MainWindow(_Settings(), None)
    w1.open_case(case)
    w1.console.write("Iteration 7   continuity 1.0e-03", "#2e7d32")
    w1.dialog_state["contours"] = {"key": "T", "levels": 30}
    w1.show_page("methods")
    w1._save_session()
    w1._session_timer.stop()
    data = json.loads((case / mw.SESSION_FILE).read_text(encoding="utf-8"))
    assert ["Iteration 7   continuity 1.0e-03", "#2e7d32"] in data["console"]
    assert data["page"] == "methods"

    w2 = mw.MainWindow(_Settings(), None)
    w2.open_case(case)
    w2.console._flush()
    text = w2.console.text.toPlainText()
    assert "Iteration 7   continuity 1.0e-03" in text
    assert "previous session" in text
    assert text.index("Iteration 7") < text.rindex(f"Reading case {case}")
    assert w2.dialog_state["contours"] == {"key": "T", "levels": 30}
    assert w2.pages_stack.currentWidget() is w2.pages["methods"]
    # yeniden açılan pencerenin kaydı eski satırları da taşır (ikinci kapat-aç da aynı kalır)
    w2._save_session()
    again = json.loads((case / mw.SESSION_FILE).read_text(encoding="utf-8"))
    assert ["Iteration 7   continuity 1.0e-03", "#2e7d32"] in again["console"]
    w2._session_timer.stop()


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_report_points_are_recorded(app, comp, monkeypatch, tmp_path):
    mw = _foamstudio(monkeypatch, comp)
    w = mw.MainWindow(_Settings(), None)
    w._session_timer.stop()

    class _Plot:
        def __init__(self):
            self.pts = []

        def add_point(self, *a):
            self.pts.append(a)

    rp = _Plot()
    w._report_point(rp, "mfr", "mfr", 12, 0.25)
    assert rp.pts == [("mfr", 12, 0.25)]
    assert w.report_points == {"mfr": [["mfr", 12, 0.25]]}


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_saved_contour_display_is_redrawn_when_results_exist(app, comp, monkeypatch, tmp_path):
    mw = _foamstudio(monkeypatch, comp)
    case = tmp_path / "case"
    (case / "processor0" / "0.002").mkdir(parents=True)
    (case / "processor0" / "0.002" / "U").write_text("u")
    params = {"key": "temperature", "surfaces": ["outlet"], "levels": 20}
    camera = [[1.0, 2.0, 3.0], [0.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
    (case / mw.SESSION_FILE).write_text(json.dumps({
        "console": [["Calculation complete.", "#2e7d32"]],
        "graphics": ["contour", params], "camera": camera, "tab": "graphics"}), encoding="utf-8")
    w = mw.MainWindow(_Settings(), None)
    w._session_timer.stop()
    calls = []
    monkeypatch.setattr(w, "reload_graphics", lambda **kw: calls.append(kw))
    w.open_case(case)
    assert w.graphics.current == ("contour", params)
    assert len(calls) == 1 and callable(calls[0]["then"])


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_saved_display_not_redrawn_without_results(app, comp, monkeypatch, tmp_path):
    mw = _foamstudio(monkeypatch, comp)
    case = tmp_path / "case"
    case.mkdir()
    (case / mw.SESSION_FILE).write_text(json.dumps({"graphics": ["contour", {"key": "T"}]}),
                                        encoding="utf-8")
    w = mw.MainWindow(_Settings(), None)
    w._session_timer.stop()
    calls = []
    monkeypatch.setattr(w, "reload_graphics", lambda **kw: calls.append(kw))
    w.open_case(case)
    assert calls == []


@pytest.mark.parametrize("comp", ["oscar", "mihad_corrected"])
def test_last_parallel_run_core_count_kept_over_workbench_default(app, comp, monkeypatch, tmp_path):
    """4 çekirdekle koşulmuş vaka Workbench'ten (çalıştırma konumu 1) açılınca 4 çekirdekle gelir."""
    mw = _foamstudio(monkeypatch, comp)
    case = tmp_path / "case"
    for i in range(4):
        (case / f"processor{i}" / "0.003").mkdir(parents=True)
    monkeypatch.setenv("MIHAD_CFD_CORES", "4")
    w0 = mw.MainWindow(_Settings(), None)
    w0._session_timer.stop()
    w0.open_case(case)
    w0.model.run.cores = 4
    w0.model.managed = True
    w0.model.save(case)
    monkeypatch.setenv("MIHAD_CFD_CORES", "1")
    w = mw.MainWindow(_Settings(), None)
    w._session_timer.stop()
    w.open_case(case)
    assert w.model.run.cores == 4
    # bölüm sayısı kayıtla uyuşmuyorsa Workbench'in değeri geçerli kalır
    (case / "processor3").rename(case / "spare3")
    w2 = mw.MainWindow(_Settings(), None)
    w2._session_timer.stop()
    w2.open_case(case)
    assert w2.model.run.cores == 1
