"""Ayrık hücre işleri (CANLI_IZLEME_PLAN §9 A 8 + Aşama 3 çekirdeği): MTAGWB_DETACH=1, sahte araçlı GERÇEK
PolyMesherEngine / OscarSetupEngine / OscarSolutionEngine; işçi ayrı süreç (run_workbench.py --cell-job)."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TESTS = Path(__file__).resolve().parent
for p in (str(ROOT), str(TESTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

from workbench.core import celljobs, detjob  # noqa: E402
from workbench.core.journal import make_engine_registry  # noqa: E402
from workbench.core.project import Project  # noqa: E402
from workbench.core.settings import WorkbenchSettings  # noqa: E402
from workbench.core.states import CellState as S  # noqa: E402
from workbench.core.update import Updater  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="sahte araçlar shebang betikleri (POSIX)")

FT = str(TESTS / "detjob_fakes" / "fake_tool.py")
PMGUI = ROOT / "bilesenler" / "polymesher" / "pmgui"
FOAMSTUDIO = ROOT / "bilesenler" / "oscar" / "GUI" / "foamstudio"

APP = '''#!{py}
import os, sys, subprocess, runpy
name = os.path.basename(sys.argv[0]); name = name[:-4] if name.endswith(".exe") else name
a = sys.argv[1:]
if name == "mpiexec":
    i = a.index("-n"); sys.exit(subprocess.call(a[i + 2:]))
case = a[a.index("-case") + 1] if "-case" in a else "."
FT = {ft!r}
sys.argv = [FT, "--solver", "-case", case] if name.endswith("Foam") else [FT, "--util", name]
runpy.run_path(FT, run_name="__main__")
'''

# izleme "arayüzü": DETJOB_WATCH işini JobFollower ile izler, satırları dosyaya yazar
WATCH_GUI = '''import os, sys, json, time
sys.path.insert(0, {lib!r})
import detjob as dj
out = open(os.environ["WATCH_OUT"], "a", encoding="utf-8")
f = dj.JobFollower(os.environ["DETJOB_WATCH"], from_start=True)
out.write("#OPEN\\n"); out.flush()
while not f.finished:
    for ev in f.poll():
        if ev[0] == "line":
            out.write("L " + ev[2] + "\\n")
        elif ev[0] == "finished":
            out.write("#FINISHED " + ev[1].state + "\\n")
    out.flush()
    time.sleep(0.05)
'''

pytestmark = [pytestmark, pytest.mark.skipif(not PMGUI.is_dir() or not FOAMSTUDIO.is_dir(),
                                             reason="bileşen kaynakları yok")]


def _exe(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_DETACH", "1")
    monkeypatch.setenv("MTAGWB_ENGINE_FACTORY", "detjob_fakes.celljob_registry:make_registry")
    monkeypatch.setenv("FAKE_TOOL_DELAY", "0.02")
    monkeypatch.setenv("FAKE_TOOL_ITERS", "12")
    monkeypatch.delenv("MTAGWB_FAKE_ENGINES", raising=False)
    md = tmp_path / "mesher"
    md.mkdir()
    os.symlink(PMGUI, md / "pmgui")
    _exe(md / "polyMesher", f"#!{sys.executable}\nimport runpy, sys\nsys.argv[0] = {FT!r}\n"
                            f"runpy.run_path({FT!r}, run_name='__main__')\n")
    (md / "polymesher_gui.py").write_text(WATCH_GUI.format(lib=str(PMGUI)), encoding="utf-8")
    sd = tmp_path / "solver"
    (sd / "GUI").mkdir(parents=True)
    os.symlink(FOAMSTUDIO, sd / "GUI" / "foamstudio")
    (sd / "GUI" / "run_foamstudio.py").write_text(WATCH_GUI.format(lib=str(FOAMSTUDIO / "core")), encoding="utf-8")
    root = sd / "openfoam"
    (root / "etc").mkdir(parents=True)
    (root / "bin").mkdir()
    (root / "bin" / "libOpenFOAM.dll").write_text("")
    (root / "bin" / "msmpi.dll").write_text("")
    app = APP.format(py=sys.executable, ft=FT)
    for a in ("simpleFoam", "decomposePar", "reconstructPar", "mapFields", "renumberMesh"):
        _exe(root / "bin" / f"{a}.exe", app)
    _exe(root / "mpi" / "bin" / "mpiexec.exe", app)
    # sahte "arayüz" düz Python betiği: PyQt5 + vtk gerekmez (CI ortamında yok)
    st = WorkbenchSettings(mesher_dir=str(md), solver_dir=str(sd), solver_python=sys.executable,
                           mesher_python=sys.executable)
    return {"tmp": tmp_path, "settings": st, "mesher": md, "solver": sd}


def make_project(env, name="p"):
    p = Project()
    p.save(env["tmp"] / name / f"{name}.wbpj")
    p.add_system("fluid_flow")
    p.set_cell_settings("A1", {"pcad": "g.pcad"})
    p.save()
    return p


def make_updater(p, env, logs=None):
    logs = logs if logs is not None else []
    u = Updater(p, make_engine_registry(), log=lambda lvl, t: logs.append((lvl, t)), settings=env["settings"])
    u.logs = logs
    return u


def wait_for(pred, timeout=20.0, poll=0.05):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if pred():
            return True
        time.sleep(poll)
    return bool(pred())


def job_log_has(u, uid, text):
    j = u.cell_job(uid)
    if j is None or not j.active():
        return False
    try:
        return text in (Path(j.job_dir) / "log.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def in_thread(fn):
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("r", fn()), daemon=True)
    t.start()
    box["t"] = t
    return box


def _norm(o, root):
    return json.loads(json.dumps(o, default=str).replace(str(root), "<R>"))


# ------------------------------------------------------------------------------------------------- 8a
def test_detached_update_same_as_in_process(env, monkeypatch):
    p0 = make_project(env, "ic")
    u0 = make_updater(p0, env)
    monkeypatch.setenv("MTAGWB_DETACH", "0")
    assert u0.update_cell("A4"), u0.logs[-5:]
    assert u0.cell_job("A2") is None
    monkeypatch.setenv("MTAGWB_DETACH", "1")
    p1 = make_project(env, "ay")
    seen = []
    u1 = make_updater(p1, env)
    u1.on_cell_job = lambda uid, d: seen.append((uid, d["state"], d["kind"]))
    assert u1.update_cell("A4"), u1.logs[-8:]
    for uid in ("A2", "A4"):
        c0, c1 = p0.get_cell(uid), p1.get_cell(uid)
        assert c1.state == S.UP_TO_DATE
        assert c0.last_out_params == c1.last_out_params
        assert _norm(c0.outputs, p0.dir) == _norm(c1.outputs, p1.dir)
        assert re.sub(r"\(\d+ s\)", "", c0.message) == re.sub(r"\(\d+ s\)", "", c1.message)
        j = u1.cell_job(uid)
        assert j is not None and j.state == "done" and j.kind == "engine"
        assert j.input_key == celljobs.input_key(u1.engine_for(c1), u1.make_context(c1))
    assert [s[0] for s in seen] == ["A2", "A4"] and all(k == "engine" for _u, _s, k in seen)
    # MiHAD günlüğüne işçinin satırları aktarıldı
    assert any("RESULT: mesh valid" in t for _l, t in u1.logs)
    assert u1.cell_job("A3") is None          # Kurulum süreç içinde (detached_update=False)
    # ayrık işte publish edilen izleme verisi
    w = u1.cell_job("A4").watch
    assert w["phase"] in ("solver", "post") and w["solver"] == "simpleFoam" and w["log"].endswith("log.simpleFoam")
    assert u1.cell_job("A2").watch["gui_ready"] is True


# ------------------------------------------------------------------------------------------------- 8b
def test_cancel_marks_interrupted_and_stops_tool(env, monkeypatch):
    monkeypatch.setenv("FAKE_TOOL_DELAY", "0.4")
    p = make_project(env)
    u = make_updater(p, env)
    cancel = threading.Event()
    box = in_thread(lambda: u.update_cell("A2", cancel=cancel))
    assert wait_for(lambda: job_log_has(u, "A2", "[2]"))
    cancel.set()
    box["t"].join(20)
    assert box["r"] is False
    c = p.get_cell("A2")
    assert c.state == S.INTERRUPTED and c.message == "İptal edildi"
    j = u.cell_job("A2")
    assert j.state == "cancelled"
    assert "RESULT:" not in (p.cell_dir("A2") / "polyMesher.log").read_text()


def test_solution_graceful_stop_writes_and_interrupts(env, monkeypatch):
    p = make_project(env)
    u = make_updater(p, env)
    assert u.update_cell("A3")
    monkeypatch.setenv("FAKE_TOOL_ITERS", "100000")
    monkeypatch.setenv("FAKE_TOOL_DELAY", "0.02")
    cancel = threading.Event()
    box = in_thread(lambda: u.update_cell("A4", cancel=cancel))
    assert wait_for(lambda: job_log_has(u, "A4", "Time = "))
    cancel.set()
    box["t"].join(30)
    assert box["r"] is False and p.get_cell("A4").state == S.INTERRUPTED
    case = p.cell_dir("A4") / "case"
    log = (case / "log.simpleFoam").read_text()
    assert "writeNow" in log and log.rstrip().endswith("End")     # foamstudio.stop ile nazik durdu
    assert not (case / "foamstudio.stop").exists()
    assert u.cell_job("A4").state == "cancelled"


def test_force_stop_kills_unresponsive_solver(env, monkeypatch):
    p = make_project(env)
    u = make_updater(p, env)
    assert u.update_cell("A3")
    p.set_cell_settings("A4", {"stop_grace_s": 60})
    monkeypatch.setenv("FAKE_TOOL_ITERS", "100000")
    monkeypatch.setenv("FAKE_TOOL_IGNORE_STOP", "1")
    cancel = threading.Event()
    box = in_thread(lambda: u.update_cell("A4", cancel=cancel))
    assert wait_for(lambda: job_log_has(u, "A4", "Time = "))
    cancel.set()                                   # nazik: çözücü yok sayar
    time.sleep(1.0)
    assert u.cell_job("A4").state == "stopping"
    t0 = time.monotonic()
    u.force_stop()
    box["t"].join(20)
    assert time.monotonic() - t0 < 8
    assert box["r"] is False and p.get_cell("A4").state == S.INTERRUPTED
    j = u.cell_job("A4")
    assert j.state == "cancelled" and j.cancel_force


# ------------------------------------------------------------------------------------------------- 8c
def test_detach_then_adopt_after_reopen(env, monkeypatch):
    monkeypatch.setenv("FAKE_TOOL_DELAY", "0.3")
    p = make_project(env)
    u = make_updater(p, env)
    box = in_thread(lambda: u.update_cell("A2"))
    assert wait_for(lambda: job_log_has(u, "A2", "[1]"))
    u.detach()
    box["t"].join(10)
    assert box["r"] is False
    assert p.get_cell("A2").state == S.PENDING
    assert any("arka planda sürüyor" in t for _l, t in u.logs)
    j = u.cell_job("A2")
    assert j.active()
    p.save()
    # MiHAD "kapandı": yeni proje nesnesi
    p2 = Project.load(p.path)
    assert p2.get_cell("A2").state == S.INTERRUPTED
    u2 = make_updater(p2, env)
    states = []
    u2.on_cell_job = lambda uid, d: states.append((uid, p2.get_cell(uid).state, d["state"]))
    res = u2.adopt_running()
    assert res == {"A2": True}
    assert states and states[0][0] == "A2" and states[0][1] == S.PENDING and states[0][2] in detjob.ACTIVE
    c = p2.get_cell("A2")
    assert c.state == S.UP_TO_DATE and c.outputs["cells"] == 6200
    assert (Path(c.outputs["foam_case"]) / "constant" / "polyMesh" / "boundary").is_file()
    # aynı iş ikinci kez uygulanmaz (hücre güncel)
    assert make_updater(p2, env).adopt_running() == {}
    # tek iş klasörü
    assert len([d for d in (p.cell_dir("A2") / ".detjob").iterdir() if d.is_dir()]) == 1


def test_finished_while_closed_is_applied(env, monkeypatch):
    monkeypatch.setenv("FAKE_TOOL_DELAY", "0.15")
    p = make_project(env)
    u = make_updater(p, env)
    box = in_thread(lambda: u.update_cell("A2"))
    assert wait_for(lambda: job_log_has(u, "A2", "[1]"))
    u.detach()
    box["t"].join(10)
    p.save()
    j = detjob.wait(u.cell_job("A2"), timeout=30)
    assert j.state == "done"
    p2 = Project.load(p.path)
    u2 = make_updater(p2, env)
    assert u2.adopt_running() == {"A2": True}
    assert p2.get_cell("A2").state == S.UP_TO_DATE
    assert any("kapalıyken biten" in t for _l, t in u2.logs)
    # Ağ güncel → zincirin geri kalanı normal güncellenebilir
    assert u2.update_cell("A3")


def test_input_key_mismatch_not_applied(env, monkeypatch):
    monkeypatch.setenv("FAKE_TOOL_DELAY", "0.15")
    p = make_project(env)
    u = make_updater(p, env)
    box = in_thread(lambda: u.update_cell("A2"))
    assert wait_for(lambda: job_log_has(u, "A2", "[1]"))
    u.detach()
    box["t"].join(10)
    # iş sürerken farklı girdilerle güncelleme: reddedilir
    p.set_cell_settings("A2", {"fluent": False})
    assert u.update_cell("A2") is False
    assert "farklı girdilerle" in p.get_cell("A2").message
    p.save()
    assert detjob.wait(u.cell_job("A2"), timeout=30).state == "done"
    p2 = Project.load(p.path)
    u2 = make_updater(p2, env)
    assert u2.adopt_running() == {}
    assert p2.get_cell("A2").state != S.UP_TO_DATE


def test_reattach_same_inputs_does_not_restart(env, monkeypatch):
    monkeypatch.setenv("FAKE_TOOL_DELAY", "0.2")
    p = make_project(env)
    u = make_updater(p, env)
    box = in_thread(lambda: u.update_cell("A2"))
    assert wait_for(lambda: job_log_has(u, "A2", "[1]"))
    u.detach()
    box["t"].join(10)
    jid = u.cell_job("A2").job_id
    assert u.update_cell("A2")
    assert u.cell_job("A2").job_id == jid
    assert any("Süren iş izleniyor" in t for _l, t in u.logs)


def test_disabled_and_fake_engines_run_in_process(env, monkeypatch):
    reg = make_engine_registry()
    assert celljobs.enabled(reg.get("polymesher"))
    assert not celljobs.enabled(reg.get("polymesher"), "dp1")
    assert not celljobs.enabled(reg.get("oscar_setup"))
    monkeypatch.setenv("MTAGWB_DETACH", "0")
    assert not celljobs.enabled(reg.get("polymesher"))
    monkeypatch.setenv("MTAGWB_DETACH", "1")
    from workbench.engines import default_registry
    fake = default_registry(fake=True)
    assert not celljobs.enabled(fake.get("polymesher")) and not celljobs.enabled(fake.get("oscar_solution"))
    cmd = celljobs.worker_cmd()
    assert cmd[-2:] == ["--cell-job", "{job_dir}"] and cmd[-3].endswith("run_workbench.py")


# ------------------------------------------------------------------------------------------------- Aşama 3 çekirdek
@pytest.mark.parametrize("uid", ["A2", "A4"])
def test_e2e_core_watch_close_reopen(env, monkeypatch, uid):
    """watch → sahte arayüz (DETJOB_WATCH + JobFollower) → kapat → iş sürer → yeniden aç → geçmiş+canlı satır sayısı =
    log satır sayısı → bitiş → UP_TO_DATE."""
    p = make_project(env)
    u = make_updater(p, env)
    if uid == "A4":
        assert u.update_cell("A3")
        monkeypatch.setenv("FAKE_TOOL_ITERS", "60")
        monkeypatch.setenv("FAKE_TOOL_DELAY", "0.05")
    else:
        monkeypatch.setenv("FAKE_TOOL_DELAY", "0.3")
    out = env["tmp"] / f"watch_{uid}.txt"
    monkeypatch.setenv("WATCH_OUT", str(out))
    box = in_thread(lambda: u.update_cell(uid))
    assert wait_for(lambda: (u.cell_job(uid) is not None and u.cell_job(uid).watch.get("gui_ready")
                             and u.cell_job(uid).watch.get("phase") in ("mesh", "solver")), 30)
    cell = p.get_cell(uid)
    eng = u.engine_for(cell)
    job = u.cell_job(uid)
    g1 = eng.watch(u.make_context(cell), job)
    assert g1 is not None
    assert wait_for(lambda: out.is_file() and out.read_text().count("L ") >= 3)
    g1.kill()                      # arayüz kapandı
    g1.wait(5)
    assert u.cell_job(uid).active()
    u.detach()                     # MiHAD da bıraktı
    box["t"].join(10)
    assert p.get_cell(uid).state == S.PENDING
    out.unlink()
    g2 = eng.watch(u.make_context(cell), u.cell_job(uid))
    g2.wait(60)
    text = out.read_text(encoding="utf-8").splitlines()
    assert text[-1] == "#FINISHED done"
    got = [l[2:] for l in text if l.startswith("L ")]
    log = (Path(job.job_dir) / "log.txt").read_text(encoding="utf-8").splitlines()
    assert got == log
    p.save()
    p2 = Project.load(p.path)
    assert make_updater(p2, env).adopt_running() == {uid: True}
    assert p2.get_cell(uid).state == S.UP_TO_DATE


# ------------------------------------------------------------------------------------- denetim ekleri
def test_reset_cell_refused_while_job_active(env, monkeypatch):
    """Hücre dizininde ayrık iş sürerken Sıfırla dizini silmez (iş ve aracı yetim kalırdı); iş durunca sıfırlanır."""
    monkeypatch.setenv("FAKE_TOOL_DELAY", "0.3")
    p = make_project(env)
    u = make_updater(p, env)
    box = in_thread(lambda: u.update_cell("A2"))
    assert wait_for(lambda: job_log_has(u, "A2", "[1]"))
    u.detach()
    box["t"].join(10)
    j = u.cell_job("A2")
    assert j.active()
    with pytest.raises(ValueError, match="arka planda bir iş sürüyor"):
        p.reset_cell("A2")
    assert Path(j.job_dir).is_dir() and detjob.get(j.job_dir).active()
    detjob.cancel(j, force=True)
    assert detjob.wait(j, 20).state == "cancelled"
    p.reset_cell("A2")
    assert not p.cell_dir("A2", create=False).exists() or not (p.cell_dir("A2", create=False) / ".detjob").exists()


def test_save_as_does_not_copy_job_records(env, monkeypatch):
    """Farklı Kaydet: .detjob/ (eski konuma bağlı iş kayıtları) yeni proje klasörüne kopyalanmaz."""
    p = make_project(env)
    u = make_updater(p, env)
    assert u.update_cell("A2") is True
    assert (p.cell_dir("A2") / ".detjob").is_dir()
    p.save(env["tmp"] / "kopya" / "yeni.wbpj")
    assert (p.cell_dir("A2") / "foamCase").is_dir()
    assert not (p.cell_dir("A2") / ".detjob").exists()
    assert make_updater(p, env).cell_job("A2") is None


def test_snapshot_carries_user_site_when_parent_uses_it(env, monkeypatch, tmp_path):
    """İşçi `-I` ile çalışır (kullanıcı site-packages kapalı): MiHAD onu kullanıyorsa anlık görüntüyle işçiye taşınır."""
    import site
    us = tmp_path / "usersite"
    us.mkdir()
    monkeypatch.setattr(site, "getusersitepackages", lambda: str(us))
    assert celljobs._site_dirs() == []                  # MiHAD kullanmıyor: taşınmaz
    monkeypatch.syspath_prepend(str(us))
    assert celljobs._site_dirs() == [str(us)]


def test_solution_update_refused_while_foamstudio_own_job_runs_in_case(env, monkeypatch):
    """Çözüm vakasında FoamStudio'nun kendi (ayrık) hesabı sürerken hücre güncellenmez: _copy_case vakayı (ve süren
    işin kayıtlarını) silerdi. İş bitince güncelleme normal çalışır."""
    p = make_project(env)
    u = make_updater(p, env)
    assert u.update_cell("A3")
    case = p.cell_dir("A4") / "case"
    case.mkdir(parents=True, exist_ok=True)
    marker = case / "dokunma.txt"
    marker.write_text("x", encoding="utf-8")
    ft = str(Path(__file__).resolve().parent / "detjob_fakes" / "fake_tool.py")
    j = detjob.start_chain(case, [detjob.Step("bekle", [sys.executable, ft, "--sleep", "60"], str(case))],
                           tool="openfoam", title="simpleFoam - case", owner={"app": "foamstudio"})
    try:
        assert u.update_cell("A4") is False
        c = p.get_cell("A4")
        assert c.state == S.FAILED and "MiHAD CFD" in c.message
        assert marker.is_file() and detjob.get(j.job_dir).active()
    finally:
        detjob.cancel(j, force=True)
        detjob.wait(j, 20)
    assert u.update_cell("A4") is True and not marker.exists()
