"""Canlı izleme — workbench MCP (docs/CANLI_IZLEME_PLAN.md §7, §9 D-5).

* Dosya kipi: update (ayrık işçi) -> get_update_status.cell_jobs dolu -> tail_cell_log -> watch_cell (sahte arayüz
  DETJOB_WATCH ile işi izler) -> cancel_update(force=true) sonrası yetim süreç yok.
* Canlı kip (sahte köprü): status.cell_jobs, open_cell_tool(watch), tail_cell_log, stop_update{force}.
Gerçek PolyMesherEngine + sahte araçlar (tests/detjob_fakes); POSIX.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from wbmcp_support import REPO, FakeBridge, call, run_client, text_of  # noqa: E402

_TESTS = str(REPO / "tests")
if _TESTS not in sys.path:
    sys.path.insert(0, _TESTS)

from test_celljobs import APP, FOAMSTUDIO, FT, PMGUI, WATCH_GUI, _exe  # noqa: E402

from workbench.core import detjob  # noqa: E402

pytestmark = [pytest.mark.skipif(sys.platform == "win32", reason="sahte araçlar shebang betikleri (POSIX)"),
              pytest.mark.skipif(not PMGUI.is_dir() or not FOAMSTUDIO.is_dir(), reason="bileşen kaynakları yok")]

FACTORY = "tests.detjob_fakes.celljob_registry:make_registry"


@pytest.fixture
def tools(tmp_path, monkeypatch):
    """Sahte polyMesher/OpenFOAM kurulumu + ayar dosyası (MCP işçisi WorkbenchSettings.load() okur)."""
    from workbench.core.settings import WorkbenchSettings
    monkeypatch.setenv("MTAGWB_DETACH", "1")
    monkeypatch.setenv("MTAGWB_ENGINE_FACTORY", FACTORY)
    monkeypatch.delenv("MTAGWB_FAKE_ENGINES", raising=False)
    monkeypatch.setenv("FAKE_TOOL_DELAY", "0.4")
    monkeypatch.setenv("FAKE_TOOL_ITERS", "12")
    out = tmp_path / "izle.txt"
    monkeypatch.setenv("WATCH_OUT", str(out))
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
    for f in ("libOpenFOAM.dll", "msmpi.dll"):
        (root / "bin" / f).write_text("")
    app = APP.format(py=sys.executable, ft=FT)
    for a in ("simpleFoam", "decomposePar", "reconstructPar", "mapFields", "renumberMesh"):
        _exe(root / "bin" / f"{a}.exe", app)
    _exe(root / "mpi" / "bin" / "mpiexec.exe", app)
    st = WorkbenchSettings(mesher_dir=str(md), solver_dir=str(sd), solver_python=sys.executable)
    st.save()
    return {"out": out, "settings": st}


def _project(cfg, name="canli"):
    from workbench.core.project import Project
    p = Project()
    p.save(cfg.work_dir / name / f"{name}.wbpj")
    p.add_system("fluid_flow")
    p.set_cell_settings("A1", {"pcad": "g.pcad"})
    p.save()
    return p


def _wait_pred(pred, timeout=30.0, poll=0.1):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if pred():
            return True
        time.sleep(poll)
    return bool(pred())


def test_file_mode_cell_jobs_tail_watch_force_cancel(make_cfg, tools):
    cfg = make_cfg()
    p = _project(cfg)
    prj = str(p.path)

    async def body(c):
        u = (await call(c, "update", {"scope": "cell", "target": "A2", "project": prj})).structured_content
        uid = u["update_id"]
        st = None
        for _ in range(60):
            st = (await call(c, "get_update_status", {"update_id": uid, "wait_sec": 0.5})).structured_content
            cj = st.get("cell_jobs") or []
            if cj and cj[0].get("state") == "running" and cj[0].get("phase") == "mesh":
                break
        cj = st["cell_jobs"]
        assert [j["cell"] for j in cj] == ["A2"] and cj[0]["tool"] == "polymesher", st
        job_dir = cj[0]["job_dir"]
        assert Path(job_dir).parent == p.cell_dir("A2") / ".detjob"
        # tail_cell_log: araç logu (polyMesher.log) ve olay günlüğü
        for _ in range(40):
            t = (await call(c, "tail_cell_log", {"cell": "A2", "project": prj, "lines": 5})).structured_content
            if t["lines"]:
                break
            time.sleep(0.2)
        assert t["source"] == "tool" and t["log_path"].endswith("polyMesher.log") and 0 < len(t["lines"]) <= 5
        assert t["job"]["state"] in ("running", "stopping") and "hint_tr" in t
        e = (await call(c, "tail_cell_log", {"cell": "A:mesh", "project": prj, "source": "engine"})).structured_content
        assert e["source"] == "engine" and e["log_path"] == str(Path(job_dir) / "log.txt")
        # watch_cell (dosya kipi): sunucu sahte arayüzü DETJOB_WATCH ile açar
        w = (await call(c, "watch_cell", {"cell": "A2", "project": prj})).structured_content
        assert w["opened"] and w["pid"] and w["mode"] == "file"
        assert _wait_pred(lambda: tools["out"].is_file() and tools["out"].read_text().count("L ") >= 2)
        # zorla iptal: işçi ve hücre işi (polyMesher) sonlanır, yetim kalmaz
        rn = detjob.read_json(Path(job_dir) / "runner.json") or {}
        x = (await call(c, "cancel_update", {"update_id": uid, "force": True})).structured_content
        assert x["finished"] or x["state"] in ("cancelled", "error"), x
        j = detjob.get(job_dir)
        assert not j.active() and j.state in ("cancelled", "error")
        for pid in (rn.get("runner_pid"), rn.get("child_pid")):
            if pid:
                assert _wait_pred(lambda pid=pid: not detjob.pid_alive(pid), 10), pid
        s = (await call(c, "get_update_status", {"update_id": uid})).structured_content
        assert s["finished"] and s["cell_jobs"][0]["state"] in ("cancelled", "error")
        # iş yokken / desteklenmeyen hücrede
        r = await call(c, "watch_cell", {"cell": "A2", "project": prj}, ok=False)
        assert "[not_found]" in text_of(r)
        r = await call(c, "tail_cell_log", {"cell": "A3", "project": prj}, ok=False)
        assert "[not_found]" in text_of(r)
    run_client(cfg, body)


def test_file_mode_cell_jobs_listed_and_finished(make_cfg, tools, monkeypatch):
    """Tam koşu: işçi durum.json'a cell_jobs yazar; bitişte hücre işi done, tail_cell_log bitmiş işi de okur."""
    monkeypatch.setenv("FAKE_TOOL_DELAY", "0.02")
    cfg = make_cfg()
    p = _project(cfg, "tam")
    prj = str(p.path)

    async def body(c):
        u = (await call(c, "update", {"scope": "cell", "target": "A2", "project": prj})).structured_content
        for _ in range(60):
            s = (await call(c, "get_update_status", {"update_id": u["update_id"], "wait_sec": 2})).structured_content
            if s["finished"]:
                break
        assert s["ok"], s
        assert [j["cell"] for j in s["cell_jobs"]] == ["A2"] and s["cell_jobs"][0]["state"] == "done"
        t = (await call(c, "tail_cell_log", {"cell": "A2", "project": prj})).structured_content
        assert any("RESULT:" in ln for ln in t["lines"]) and "hint_tr" not in t
    run_client(cfg, body)


def test_live_mode_watch_tail_and_force_stop(make_cfg, tmp_path):
    cfg = make_cfg()
    anchor = tmp_path / "hucre"
    anchor.mkdir()
    step_log = anchor / "arac.log"
    job = detjob.start_chain(anchor, [detjob.Step(
        name="arac", argv=[sys.executable, "-c", "print('satir 1'); print('satir 2', flush=True)"], cwd=str(anchor),
        log=str(step_log))], tool="polymesher", title="sahte", owner={"app": "mihad"})
    job = detjob.wait(job, timeout=20)
    assert job.state == "done"
    with FakeBridge(cfg) as fb:
        from workbench.core.remote_ops import execute
        execute(fb.project, "add_system", {"template_id": "fluid_flow_corrected"})
        fb.cell_jobs = [{"cell": "A2", "tool": "polymesher", "state": "running", "phase": "mesh",
                         "job_dir": str(job.job_dir), "log": str(step_log), "elapsed_s": 1.0}]

        async def body(c):
            w = (await call(c, "watch_cell", {"cell": "A:mesh", "session": fb.pid})).structured_content
            assert w["mode"] == "live" and w["result"]["mode"] == "watch"
            assert ("open_cell_tool", {"cell": "A:mesh", "mode": "watch"}) in fb.calls
            g = (await call(c, "gui_command", {"command": "open_cell_tool", "cell": "A2",
                                               "session": fb.pid})).structured_content
            assert g["result"]["cell"] == "A2"
            assert ("open_cell_tool", {"cell": "A2", "mode": "auto"}) in fb.calls
            r = await call(c, "watch_cell", {"cell": "A3", "session": fb.pid}, ok=False)
            assert "[not_found]" in text_of(r)
            t = (await call(c, "tail_cell_log", {"cell": "A2", "session": fb.pid})).structured_content
            assert t["mode"] == "live" and t["lines"] == ["satir 1", "satir 2"] and t["source"] == "tool"
            st = (await call(c, "gui_command", {"command": "status", "session": fb.pid})).structured_content
            assert st["result"]["cell_jobs"][0]["cell"] == "A2"
            await call(c, "update", {"scope": "cell", "target": "A1", "session": fb.pid})
            s = (await call(c, "get_update_status", {"session": fb.pid})).structured_content
            assert s["cell_jobs"] and s["cell_jobs"][0]["job_dir"] == str(job.job_dir)
            await call(c, "cancel_update", {"session": fb.pid, "force": True})
            assert ("stop_update", {"force": True}) in fb.calls
            await call(c, "cancel_update", {"session": fb.pid})
            assert fb.calls[-1] == ("stop_update", {})
        run_client(cfg, body)


def test_tail_log_path_must_be_inside_cell_dir(tmp_path):
    """tail_cell_log araç logunu yalnız hücre dizini (iş çapası) altından okur: iş kaydındaki (runner.json watch.log)
    yol diskteki bir dosyadan gelir; dışarıyı gösteriyorsa motor günlüğüne düşülür."""
    from workbench_mcp import server
    cell = tmp_path / "A2"
    (cell / "case").mkdir(parents=True)
    (cell / "case" / "log.simpleFoam").write_text("x\n", encoding="utf-8")
    (tmp_path / "A20").mkdir()
    (tmp_path / "A20" / "gizli.txt").write_text("y\n", encoding="utf-8")
    assert server._inside(cell / "case" / "log.simpleFoam", str(cell))
    assert not server._inside(tmp_path / "A20" / "gizli.txt", str(cell))          # önek benzerliği yetmez
    assert not server._inside(cell / ".." / "A20" / "gizli.txt", str(cell))
    assert not server._inside(cell / "case" / "log.simpleFoam", "")
