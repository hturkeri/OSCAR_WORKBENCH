"""Canlı izleme uçtan uca — MiHAD arayüzü + MCP köprüsü (docs/CANLI_IZLEME_PLAN.md §9 Aşama 3, D-2).

Sahte araçlarla GERÇEK PolyMesherEngine / OscarSolutionEngine, offscreen MiHAD:
  Ağ (A2) / Çözüm (A4) hücresini güncelle -> çift tık (Ağ) ya da köprü open_cell_tool(watch) (Çözüm) sahte "arayüzü"
  açar (DETJOB_WATCH + JobFollower, satırları dosyaya yazar) -> arayüzü kapat -> MiHAD'i "Arka planda sürdür ve çık"
  ile kapat -> iş sürer -> yeni MiHAD + open_project kendiliğinden benimser (PENDING) -> yeniden izle: geçmiş+canlı
  satırlar = log satırları -> bitiş -> UP_TO_DATE.
Çekirdek düzeyi aynı senaryo: tests/test_celljobs.py::test_e2e_core_watch_close_reopen.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication, QThread  # noqa: E402
from PySide6.QtGui import QCloseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from test_celljobs import env, make_project  # noqa: E402,F401  (env: pytest donanımı)

from workbench.app import create_app  # noqa: E402
from workbench.core.journal import make_engine_registry  # noqa: E402
from workbench.core.states import CellState as S  # noqa: E402
from workbench.ui.mainwindow import MainWindow  # noqa: E402
from workbench.ui.mcp_bridge import McpBridge  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="sahte araçlar shebang betikleri (POSIX)")


@pytest.fixture(scope="module")
def app():
    return create_app([])


def pump_until(pred, timeout=30.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        QCoreApplication.processEvents()
        if pred():
            return True
        QThread.msleep(20)
    QCoreApplication.processEvents()
    return bool(pred())


def make_win(env):
    w = MainWindow(engines=make_engine_registry(), settings=env["settings"])
    w.confirm = False
    w.show()
    QApplication.processEvents()
    return w


def close_win(w, choice="detach", save=False):
    w.confirm = True
    # kaydedilmemiş değişiklik sorusu: "Kaydet" (üst hücre çıktıları diskte olmazsa girdi anahtarı tutmaz)
    w._confirm_discard = (lambda: w.controller.save() or True) if save else (lambda: True)
    w._ask_close_busy = lambda jobs: choice
    w.close()
    w.deleteLater()
    QApplication.processEvents()


def watch_lines(out: Path):
    try:
        text = out.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [ln[2:] for ln in text if ln.startswith("L ")]


@pytest.mark.parametrize("uid", ["A2", "A4"])
def test_e2e_ui_watch_detach_reopen_adopt(app, env, monkeypatch, uid):
    monkeypatch.setenv("MTAGWB_SETTINGS", str(env["tmp"] / "ui_settings.json"))
    p = make_project(env)
    path = p.path
    out = env["tmp"] / f"izle_{uid}.txt"
    monkeypatch.setenv("WATCH_OUT", str(out))

    w1 = make_win(env)
    assert w1.open_project(path)
    c1 = w1.controller
    pump_until(lambda: not c1.busy, 5)
    if uid == "A4":
        assert c1.update_cell("A3") and c1.wait(60000)
        assert c1.project.get_cell("A3").state == S.UP_TO_DATE
        monkeypatch.setenv("FAKE_TOOL_ITERS", "80")
        monkeypatch.setenv("FAKE_TOOL_DELAY", "0.05")
    else:
        monkeypatch.setenv("FAKE_TOOL_DELAY", "0.3")
    assert c1.update_cell(uid)

    def ready():
        j = c1.active_cell_job(uid)
        return j is not None and j.watch.get("gui_ready") and j.watch.get("phase") in ("mesh", "solver")
    assert pump_until(ready, 40)
    jobs = c1.cell_jobs()
    assert [j["cell"] for j in jobs] == [uid] and jobs[0]["state"] == "running"
    job_dir = Path(jobs[0]["job_dir"])

    # 1) izleme penceresini aç: Ağ -> çift tık; Çözüm -> MCP köprüsü open_cell_tool(watch)
    if uid == "A2":
        w1.activate_cell(uid)
    else:
        bridge = McpBridge(w1, state_dir=env["tmp"] / "kanal")
        st = bridge.handle("status", {})
        assert st["busy"] and [j["cell"] for j in st["cell_jobs"]] == [uid]
        res = bridge.handle("open_cell_tool", {"cell": uid, "mode": "watch"})
        assert res["mode"] == "watch" and res["opened"]
    assert c1.open_watchers() == [uid] and uid not in c1._edits
    assert pump_until(lambda: len(watch_lines(out)) >= 3, 30)
    g1 = c1._watchers[uid]
    g1.kill()                                      # izleme penceresi kapandı: iş sürer
    g1.wait(5)
    assert c1.active_cell_job(uid) is not None

    # 2) MiHAD "Arka planda sürdür ve çık"
    # kaydetme sorusu yok: "Arka planda sürdür ve çık" projeyi kendiliğinden kaydeder (yoksa iş benimsenmez)
    close_win(w1, "detach", save=False)
    assert not c1.busy and not c1.dirty
    j = c1.cell_job(uid)
    assert j.active(), j.state
    assert c1.project.get_cell(uid).state == S.PENDING

    # 3) yeni MiHAD: açılışta kendiliğinden benimseme
    out.unlink()
    w2 = make_win(env)
    c2 = w2.controller
    assert w2.open_project(path)
    assert pump_until(lambda: c2.busy, 5)
    assert "Çalışan işler izleniyor" in c2._label
    logs2 = []
    c2.logMessage.connect(lambda lvl, t: logs2.append((lvl, t)))
    assert pump_until(lambda: c2.project.get_cell(uid).state == S.PENDING, 10), (c2.project.get_cell(uid).state, logs2)
    assert c2.watch_cell(uid)                       # benimseme sürerken yeniden izle
    g2 = c2._watchers[uid]
    assert c2.wait(90000)
    assert c2.project.get_cell(uid).state == S.UP_TO_DATE, c2.project.get_cell(uid).message
    g2.wait(30)
    text = out.read_text(encoding="utf-8").splitlines()
    assert text[-1] == "#FINISHED done"
    log = (job_dir / "log.txt").read_text(encoding="utf-8").splitlines()
    assert watch_lines(out) == log                  # geçmiş + canlı = log satırları (eksiksiz, tekrarsız)
    assert c2.cell_jobs() == []
    # yeniden açılış: biten ve uygulanmış iş ikinci kez benimsenmez
    c2.save()
    w3 = make_win(env)
    assert w3.open_project(path)
    pump_until(lambda: False, 0.3)
    assert not w3.controller.busy
    assert w3.controller.project.get_cell(uid).state == S.UP_TO_DATE
    close_win(w3)
    close_win(w2)


def test_e2e_ui_stop_two_stages_real_solver(app, env, monkeypatch):
    """Çözüm sürerken Durdur: nazik istek (çözücü foamstudio.stop'u yok sayar) -> ikinci Durdur zorla sonlandırır."""
    monkeypatch.setenv("MTAGWB_SETTINGS", str(env["tmp"] / "ui_settings.json"))
    p = make_project(env)
    p.set_cell_settings("A4", {"stop_grace_s": 60})
    p.save()
    w = make_win(env)
    c = w.controller
    assert w.open_project(p.path)
    assert c.update_cell("A3") and c.wait(60000)
    monkeypatch.setenv("FAKE_TOOL_ITERS", "100000")
    monkeypatch.setenv("FAKE_TOOL_IGNORE_STOP", "1")
    assert c.update_cell("A4")
    assert pump_until(lambda: (c.active_cell_job("A4") is not None
                               and c.active_cell_job("A4").watch.get("phase") == "solver"), 40)
    c.stop()
    assert pump_until(lambda: c.cell_job("A4").state == "stopping", 10)
    pump_until(lambda: False, 0.5)
    assert c.busy                                    # çözücü nazik isteği yok sayıyor
    t0 = time.monotonic()
    c.stop()                                         # ikinci Durdur: zorla
    assert c.wait(20000) and time.monotonic() - t0 < 10
    j = c.cell_job("A4")
    assert j.state == "cancelled" and j.cancel_force
    assert c.project.get_cell("A4").state == S.INTERRUPTED
    w.close()
    w.deleteLater()
    QApplication.processEvents()
