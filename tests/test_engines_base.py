import json
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, make_cell, make_ctx, settings, write_exe  # noqa: E402

from workbench.engines import base  # noqa: E402
from workbench.engines import default_registry  # noqa: E402


def test_run_process_lines_and_capture(tmp_path):
    out, cap = [], []
    rc = base.run_process([sys.executable, "-u", "-c", "import sys;print('a');print('b',file=sys.stderr);sys.exit(3)"],
                          cwd=tmp_path, log=out.append, capture=cap, log_file=tmp_path / "l.txt")
    assert rc == 3
    assert cap == ["a", "b"]
    assert out[0].startswith("> ") and out[1:] == ["a", "b"]
    assert (tmp_path / "l.txt").read_text() == "a\nb\n"


def test_run_process_start_failed(tmp_path):
    out = []
    rc = base.run_process([str(tmp_path / "yok.exe")], log=out.append)
    assert rc == base.RC_START_FAILED and "başlatılamadı" in out[-1]


def test_run_process_cancel_kills_process_tree(tmp_path):
    """Ana süreç bir alt süreç doğurur; iptalde ikisi de ölmeli (killpg / taskkill /T)."""
    pidfile = tmp_path / "child.pid"
    code = ("import subprocess,sys,time\n"
            f"p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])\n"
            f"open({str(pidfile)!r},'w').write(str(p.pid))\n"
            "print('basladi',flush=True)\ntime.sleep(60)\n")
    cancel = threading.Event()
    out = []
    t = threading.Thread(target=lambda: out.append(base.run_process([sys.executable, "-c", code], cancel=cancel)))
    t0 = time.monotonic()
    t.start()
    for _ in range(100):
        if pidfile.exists() and pidfile.read_text():
            break
        time.sleep(0.05)
    cancel.set()
    t.join(15)
    assert not t.is_alive() and time.monotonic() - t0 < 14
    assert out == [base.RC_CANCELLED]
    pid = int(pidfile.read_text())
    time.sleep(0.3)
    with pytest.raises(OSError):
        os.kill(pid, 0) if not _is_zombie(pid) else (_ for _ in ()).throw(OSError())


def _is_zombie(pid):
    try:
        return "Z" in open(f"/proc/{pid}/stat").read().split(")")[-1].split()[0]
    except OSError:
        return False


def test_run_process_timeout(tmp_path):
    rc = base.run_process([sys.executable, "-c", "import time;time.sleep(30)"], timeout=0.5)
    assert rc == base.RC_TIMEOUT


def test_read_json_atomic_retries_partial(tmp_path):
    p = tmp_path / "x.json"
    assert base.read_json_atomic(p) is None
    p.write_text('{"a": ')

    def finish():
        time.sleep(0.2)
        base.write_json_atomic(p, {"a": 1})

    threading.Thread(target=finish).start()
    assert base.read_json_atomic(p, retries=20, delay=0.05) == {"a": 1}
    assert base.read_json_atomic(tmp_path / "bos.json") is None


def test_tool_setting_variants(monkeypatch):
    assert base.tool_setting(settings(mesher_dir="D:/m"), "mesher_dir") == "D:/m"
    assert base.tool_setting({"polymesher_dir": "Q"}, "mesher_dir") == "Q"
    d = base.tool_setting(None, "mesher_dir").replace("\\", "/")
    assert d.endswith(("bilesenler/polymesher", "Claude_Mesher_BL"))   # gömülü (depo) ya da eski dış konum
    monkeypatch.setenv("MTAGWB_SOLVER_DIR", "/x")
    assert base.tool_setting(settings(), "solver_dir") == "/x"


def test_exe_path_windows_rules(tmp_path):
    assert base.exe_path("a/b.exe") == "a/b.exe"
    assert base.exe_path(str(tmp_path / "yok")).endswith("yok.exe")
    (tmp_path / "var").write_text("x")
    assert base.exe_path(str(tmp_path / "var")) == str(tmp_path / "var")


def test_registry_and_guarded(tmp_path):
    reg = default_registry(fake=True)
    for eid in ("persistcad", "polymesher", "oscar_setup", "oscar_solution", "oscar_results", "external_data", "doe",
                "direct_opt"):
        assert eid in reg
    with pytest.raises(KeyError):
        reg.get("yok")

    class Boom(base.CellEngine):
        engine_id = "boom"
        cell_type = CellType.GEOMETRY

        @base.guarded
        def update(self, ctx):
            raise base.EngineError("kasıtlı")

    ctx = make_ctx(make_cell(), tmp_path)
    r = Boom().update(ctx)
    assert not r.ok and r.message == "kasıtlı"
    # varsayılan sözleşme
    e = base.CellEngine()
    assert e.validate(ctx) == [] and e.available_parameters(ctx) == [] and e.edit(ctx) is None
    assert e.collect_edit(ctx) is None and e.open_results(ctx) is None


def test_real_registry_has_all_engines():
    reg = default_registry(fake=False)
    types_ = {reg.get(i).cell_type for i in reg.ids()}
    assert {CellType.GEOMETRY, CellType.MESH, CellType.SETUP, CellType.SOLUTION, CellType.RESULTS,
            CellType.EXTERNAL_DATA, CellType.DOE, CellType.OPTIMIZATION} <= types_


def test_env_selects_fake(monkeypatch):
    monkeypatch.setenv("MTAGWB_FAKE_ENGINES", "1")
    assert type(default_registry().get("persistcad")).__name__ == "FakeGeometry"
    monkeypatch.delenv("MTAGWB_FAKE_ENGINES")
    assert type(default_registry().get("persistcad")).__name__ == "PersistCadEngine"


def test_fmt_num_numpy():
    import numpy as np
    from workbench.engines.base import fmt_num
    assert fmt_num(np.float64(41.25)) == "41.25" and fmt_num(np.float64(60.0)) == "60" and fmt_num(np.int64(3)) == "3"
