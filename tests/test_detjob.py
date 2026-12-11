"""detjob kabul testleri (CANLI_IZLEME_PLAN §9 A 1–6): sahte araçla gerçek ayrık süreçler."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from workbench.core import detjob as dj  # noqa: E402

FT = str(Path(__file__).resolve().parent / "detjob_fakes" / "fake_tool.py")
PY = sys.executable


def mesh_step(anchor, delay=0.05, extra=()):
    cfg = Path(anchor) / "mesh.cfg"
    cfg.write_text("output openfoam foamCase\n", encoding="utf-8")
    return dj.Step("mesh", [PY, FT, "--mesh", str(cfg), "--delay", str(delay), *extra], str(anchor),
                   log=str(Path(anchor) / "polyMesher.log"))


def solver_step(case, iters=200, delay=0.05, extra=(), grace=5.0):
    return dj.Step("solver", [PY, FT, "--solver", "-case", str(case), "--iters", str(iters), "--delay", str(delay),
                              *extra], str(case), log=str(Path(case) / "log.solver"),
                   stop_file=str(Path(case) / "foamstudio.stop"), grace_s=grace)


def wait_for(pred, timeout=10.0, poll=0.05):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if pred():
            return True
        time.sleep(poll)
    return bool(pred())


# ------------------------------------------------------------------------------------- 1
def test_chain_survives_starter_exit(tmp_path):
    a = tmp_path / "çapa yolu"
    a.mkdir()
    code = (f"import sys; sys.path.insert(0, {str(ROOT)!r})\n"
            "import os\nfrom workbench.core import detjob as dj\n"
            f"cfg = {str(a / 'mesh.cfg')!r}\nopen(cfg, 'w').write('output openfoam foamCase\\n')\n"
            f"j = dj.start_chain({str(a)!r}, [dj.Step('mesh', [{PY!r}, {FT!r}, '--mesh', cfg, '--delay', '0.15'], "
            f"{str(a)!r}, log={str(a / 'polyMesher.log')!r})], tool='polymesher', title='t', "
            "owner={'app': 'polymesher_gui'})\n"
            "print(j.job_dir, flush=True)\nos._exit(0)\n")
    r = subprocess.run([PY, "-c", code], capture_output=True, text=True, timeout=30)
    job_dir = r.stdout.strip()
    assert job_dir and Path(job_dir).is_dir(), r.stderr
    info = dj.get(job_dir)
    assert info.state in ("starting", "running")
    assert info.survives_parent_exit is True
    info = dj.wait(job_dir, timeout=30)
    assert info.state == "done" and info.rc == 0, (info, Path(job_dir, "runner.err").read_text())
    log = (a / "polyMesher.log").read_text(encoding="utf-8")
    assert log.rstrip().endswith("RESULT: mesh valid, all quality limits met")
    assert (a / "foamCase" / "constant" / "polyMesh" / "boundary").is_file()
    f = dj.JobFollower(job_dir)
    evs = f.poll()
    lines = [e[2] for e in evs if e[0] == "line"]
    assert lines == log.splitlines()
    assert evs[-1][0] == "finished" and evs[-1][1].state == "done"
    assert f.poll() == []


# ------------------------------------------------------------------------------------- 2
def test_log_follower_concurrent_partial_cp1254_and_reset(tmp_path):
    p = tmp_path / "log.txt"
    lf = dj.LogFollower(p)
    assert lf.poll() == []
    expected = [f"satır {i} " + "x" * (i % 50) for i in range(2000)]

    def writer():
        with open(p, "ab") as fh:
            for i, s in enumerate(expected):
                b = (s + "\n").encode("utf-8")
                fh.write(b[:3])
                fh.flush()
                if i % 100 == 0:
                    time.sleep(0.002)
                fh.write(b[3:])
                fh.flush()
    t = threading.Thread(target=writer)
    t.start()
    got = []
    while t.is_alive():
        got += lf.poll()
    t.join()
    got += lf.poll()
    assert got == expected
    # cp1254 baytları
    with open(p, "ab") as fh:
        fh.write("Türkçe ğüşıöç\r\n".encode("cp1254"))
        fh.write("yarım".encode("utf-8"))
    assert lf.poll() == ["Türkçe ğüşıöç"]
    with open(p, "ab") as fh:
        fh.write(" satır\n".encode("utf-8"))
    assert lf.poll() == ["yarım satır"]
    # kırpma → reset
    p.write_bytes(b"yeni\n")
    assert lf.poll() == ["yeni"] and lf.reset is True
    assert lf.poll() == [] and lf.reset is False
    # aynı boyda ama farklı başlangıç → reset
    p.write_bytes(b"YENI\nikinci\n")
    assert lf.poll() == ["YENI", "ikinci"] and lf.reset
    lf2 = dj.LogFollower(p, from_start=False)
    with open(p, "ab") as fh:
        fh.write(b"son\n")
    assert lf2.poll() == ["son"]


# ------------------------------------------------------------------------------------- 3
def test_soft_cancel_with_stop_file(tmp_path):
    case = tmp_path / "case"
    case.mkdir()
    post = dj.Step("reconstruct", [PY, FT, "--util", "reconstructPar"], str(case), log=str(case / "log.rec"),
                   role="post")
    j = dj.start_chain(case, [dj.Step("decompose", [PY, FT, "--util", "decomposePar"], str(case),
                                      log=str(case / "log.dec"), role="pre"), solver_step(case), post],
                       tool="openfoam", title="çözücü", owner={"app": "foamstudio"})
    assert wait_for(lambda: (case / "log.solver").is_file() and "Time = 3" in (case / "log.solver").read_text())
    info = dj.cancel(j, force=False, by="test")
    assert info.state == "stopping" and info.cancel_requested and not info.cancel_force
    info = dj.wait(j, timeout=20)
    assert info.state == "cancelled", info
    text = (case / "log.solver").read_text()
    assert "writeNow" in text and text.rstrip().endswith("End")
    assert (case / "log.rec").is_file()           # nazik durdurmada post adımı yine çalışır
    assert not (case / "foamstudio.stop").exists()


def _alive(pid):
    return dj.pid_alive(pid)


def test_soft_cancel_ignored_then_grace_kills_tree(tmp_path):
    case = tmp_path / "case"
    case.mkdir()
    j = dj.start_chain(case, [solver_step(case, extra=("--ignore-stop", "--spawn-child",
                                                         "--pid-file", str(case / "gc.pid")), grace=1.0)],
                       tool="openfoam", title="t", owner="test")
    assert wait_for(lambda: (case / "gc.pid").is_file() and "Time = 2" in (case / "log.solver").read_text())
    gc = int((case / "gc.pid").read_text())
    t0 = time.monotonic()
    dj.cancel(j)
    info = dj.wait(j, timeout=20)
    assert info.state == "cancelled"
    assert time.monotonic() - t0 >= 0.9
    assert wait_for(lambda: not _alive(gc), 5)
    assert "nazik durdurma süresi doldu" in Path(j.job_dir, "log.txt").read_text(encoding="utf-8")


def test_force_cancel_kills_grandchild_quickly(tmp_path):
    case = tmp_path / "case"
    case.mkdir()
    j = dj.start_chain(case, [solver_step(case, extra=("--spawn-child", "--pid-file", str(case / "gc.pid")))],
                       tool="openfoam", title="t", owner="test")
    assert wait_for(lambda: (case / "gc.pid").is_file())
    gc = int((case / "gc.pid").read_text())
    assert _alive(gc)
    t0 = time.monotonic()
    dj.cancel(j, force=True)
    info = dj.wait(j, timeout=10)
    assert info.state == "cancelled" and info.cancel_force
    assert wait_for(lambda: not _alive(gc), 5)
    assert time.monotonic() - t0 <= 5.0


# ------------------------------------------------------------------------------------- 4
def test_runner_killed_is_lost_and_reaped(tmp_path):
    case = tmp_path / "case"
    case.mkdir()
    j = dj.start_chain(case, [solver_step(case, iters=10000)], tool="openfoam", title="t", owner="test")
    assert wait_for(lambda: (dj.read_json(Path(j.job_dir) / "runner.json") or {}).get("child_pid"))
    runner = dj.read_json(Path(j.job_dir) / "runner.json")
    child = runner["child_pid"]
    os.kill(runner["runner_pid"], 9)
    assert wait_for(lambda: dj.get(j).state == "lost", 10)
    assert _alive(child)
    assert dj.find_active(case) is None
    info = dj.reap(j)
    assert info.state == "error" and info.reason == "koşucu kayboldu"
    assert wait_for(lambda: not _alive(child), 5)
    # PID yeniden kullanımı: aynı pid, farklı oluşturma zamanı → kimlik ölü sayılır
    me = os.getpid()
    ct = dj.process_ctime(me)
    assert dj.identity_alive(me, ct) and not dj.identity_alive(me, ct - 100.0)
    assert dj.kill_tree(child, (), ctime=ct - 100.0) is True  # süreç yok: True
    # yeni iş başlatılabilir (lost önceki iş start içinde biçilir)
    j2 = dj.start_chain(case, [dj.Step("kısa", [PY, FT, "--util", "x"], str(case))], tool="t", title="t",
                        owner="test")
    assert dj.wait(j2, timeout=20).state == "done"


# ------------------------------------------------------------------------------------- 5
def test_busy_find_active_parents_and_prune(tmp_path):
    cell = tmp_path / "hücre"
    case = cell / "case"
    case.mkdir(parents=True)
    j = dj.start_chain(cell, [dj.Step("uzun", [PY, FT, "--sleep", "30"], str(cell))], tool="t", title="t",
                       owner={"app": "mihad"})
    with pytest.raises(dj.JobBusy) as ei:
        dj.start_chain(cell, [dj.Step("x", [PY, FT, "--sleep", "1"], str(cell))], tool="t", title="t", owner="t")
    assert ei.value.job.job_id == j.job_id
    assert dj.find_active(case) is None
    found = dj.find_active(case, parents=1)
    assert found is not None and found.job_id == j.job_id and found.active()
    assert dj.latest(cell).job_id == j.job_id
    dj.cancel(j, force=True)
    assert dj.wait(j, timeout=10).state == "cancelled"
    ids = [j.job_id]
    for _ in range(3):
        jj = dj.start_chain(cell, [dj.Step("k", [PY, FT, "--util", "u"], str(cell))], tool="t", title="t",
                            owner={"app": "foamstudio"})
        assert dj.wait(jj, timeout=20).state == "done"
        ids.append(jj.job_id)
        time.sleep(1.05)  # iş kimliği saniye çözünürlüklü; sıralama için
    # toplanmamış arayüz işi include_uncollected ile bulunur, prune onu silmez
    last = dj.find_active(cell, include_uncollected=True)
    assert last is not None and last.job_id == ids[-1] and not last.collected
    assert dj.prune(cell, keep=1) == 1          # yalnız mihad sahipli iptal edilmiş iş silinir
    assert not Path(j.job_dir).exists()
    for jid in ids[1:]:
        dj.mark_collected(cell / ".detjob" / jid, by="test")
    assert dj.find_active(cell, include_uncollected=True) is None
    assert dj.prune(cell, keep=1) == 2
    assert dj.latest(cell).job_id == ids[-1] and dj.latest(cell).collected


def test_env_delta_and_steps_env(tmp_path):
    env = dict(os.environ)
    env["DJ_YENI"] = "ğ"
    env.pop("HOME", None)
    s, u = dj.env_delta(env)
    assert s == {"DJ_YENI": "ğ"} and "HOME" in u
    out = tmp_path / "env.json"
    code = f"import os, json; json.dump(dict(os.environ), open({str(out)!r}, 'w'))"
    j = dj.start_chain(tmp_path, [dj.Step("env", [PY, "-c", code], str(tmp_path), env_set=s, env_unset=u,
                                          path_prepend=[str(tmp_path / "bin")])], tool="t", title="t", owner="t")
    assert dj.wait(j, timeout=20).state == "done"
    e = json.loads(out.read_text())
    assert e["DJ_YENI"] == "ğ" and "HOME" not in e and e["PATH"].startswith(str(tmp_path / "bin"))


def test_failing_step_and_allow_fail(tmp_path):
    j = dj.start_chain(tmp_path, [dj.Step("a", [PY, FT, "--util", "a", "--fail"], str(tmp_path), allow_fail=True),
                                  dj.Step("b", [PY, FT, "--util", "b", "--fail"], str(tmp_path)),
                                  dj.Step("c", [PY, FT, "--util", "c"], str(tmp_path))],
                       tool="t", title="t", owner="t")
    info = dj.wait(j, timeout=20)
    assert info.state == "error" and info.rc == 1 and "b" in info.reason
    text = (Path(j.job_dir) / "log.txt").read_text(encoding="utf-8")
    assert "b: HATA" in text and "c (sahte)" not in text


# ------------------------------------------------------------------------------------- 6
def test_polymesher_mcp_layout_is_readable(tmp_path):
    d = tmp_path / "jobs" / "20260101-120000-abcd"
    d.mkdir(parents=True)
    dj.write_json_atomic(d / "job.json", {"job_id": d.name, "kind": "mesh", "label": "ağ", "cmd": [PY, FT, "x.cfg"],
                                          "cwd": str(tmp_path), "created_ts": time.time(), "server_pid": 1})
    p = subprocess.Popen([PY, "-c", "import time; time.sleep(30)"])
    try:
        dj.write_json_atomic(d / "launch.json", {"runner_pid": p.pid, "runner_ctime": dj.process_ctime(p.pid),
                                                 "survives_client_exit": True, "launched_ts": time.time()})
        dj.write_json_atomic(d / "runner.json", {"runner_pid": p.pid, "runner_ctime": dj.process_ctime(p.pid),
                                                 "child_pid": None, "started_ts": time.time(),
                                                 "heartbeat_ts": time.time()})
        (d / "log.txt").write_text("[1] a\n[2] b\n", encoding="utf-8")
        info = dj.get(d)
        assert info.state == "running" and info.kind == "chain" and info.tool == "polymesher"
        assert info.title == "ağ" and info.survives_parent_exit is True and info.anchor == str(tmp_path)
        assert info.owner["app"] == "polymesher_mcp" and info.step_count == 1
        assert info.watch["log"] == str(d / "log.txt")
        # işaretçi
        (tmp_path / ".detjob").mkdir()
        dj.write_json_atomic(tmp_path / ".detjob" / "active.json", {"schema": dj.SCHEMA, "job_id": d.name,
                                                                     "job_dir": str(d)})
        assert dj.find_active(tmp_path).job_id == d.name
        evs = dj.JobFollower(d).poll()
        assert [e[2] for e in evs if e[0] == "line"] == ["[1] a", "[2] b"]
        assert ("step", 0, "ağ", "main") in evs
        dj.write_json_atomic(d / "exit.json", {"rc": 0, "state": "done", "reason": "", "ended_ts": time.time()})
        assert dj.get(d).state == "done" and dj.find_active(tmp_path) is None
    finally:
        p.kill()
        p.wait()


def test_runner_session_engine_job(tmp_path):
    code = ("import sys, time\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            "from workbench.core import detjob as dj\n"
            "with dj.RunnerSession(sys.argv[1]) as s:\n"
            "    s.log('başladı')\n"
            "    s.publish(phase='prepare', gui_ready=False)\n"
            "    for i in range(200):\n"
            "        if s.cancel_requested():\n"
            "            s.log('iptal'); s.finish('cancelled'); break\n"
            "        if i == 5: s.publish(phase='solver', gui_ready=True, log='x.log')\n"
            "        s.log(f'adım {i}')\n"
            "        time.sleep(0.05)\n")
    script = tmp_path / "w.py"
    script.write_text(code, encoding="utf-8")
    j = dj.start_custom(tmp_path / "anc", [PY, str(script), "{job_dir}"], tool="polymesher", title="Ağ",
                        owner={"app": "mihad"}, input_key="k1", files={"ctx.json": {"a": 1}})
    assert j.kind == "engine" and j.input_key == "k1"
    assert dj.read_json(Path(j.job_dir) / "ctx.json") == {"a": 1}
    f = dj.JobFollower(j.job_dir)
    watches = []
    lines = []
    assert wait_for(lambda: (watches.extend(e[1] for e in f.poll() if e[0] == "watch") or
                             any(w.get("phase") == "solver" for w in watches)), 10)
    assert dj.get(j).phase == "solver" and dj.get(j).watch["gui_ready"] is True
    dj.cancel(j)
    while not f.finished:
        lines += [e[2] for e in f.poll() if e[0] == "line"]
        time.sleep(0.05)
    assert f.info.state == "cancelled"
    assert lines[-1] == "iptal"


def test_copied_project_ignores_foreign_jobs(tmp_path):
    import shutil
    a = tmp_path / "asıl"
    a.mkdir()
    j = dj.start_chain(a, [dj.Step("uzun", [PY, FT, "--sleep", "30"], str(a))], tool="t", title="t", owner="t")
    try:
        b = tmp_path / "kopya"
        shutil.copytree(a, b)
        assert dj.find_active(a).job_id == j.job_id
        assert dj.find_active(b) is None and dj.latest(b) is None
        # kopyada yeni iş başlatılabilir (JobBusy yok)
        j2 = dj.start_chain(b, [dj.Step("k", [PY, FT, "--util", "u"], str(b))], tool="t", title="t", owner="t")
        assert dj.wait(j2, timeout=20).state == "done" and dj.latest(b).job_id == j2.job_id
    finally:
        dj.cancel(j, force=True)
        dj.wait(j, timeout=10)


# ------------------------------------------------------------------------------------- denetim ekleri
def test_post_step_after_soft_cancel_runs_to_completion(tmp_path):
    """Nazik iptalden sonra başlayan 'post' adımı (reconstructPar) aynı nazik istekle ÖLDÜRÜLMEZ: sonuna dek çalışır
    (cancel.request diskte kaldığı için adım 0,25 sn içinde ağaçtan düşürülüyordu); zorla iptal yine durdurur."""
    case = tmp_path / "case"
    case.mkdir()
    post = dj.Step("reconstruct", [PY, FT, "--util", "reconstructPar", "--delay", "1.5"], str(case),
                   log=str(case / "log.rec"), role="post")
    j = dj.start_chain(case, [solver_step(case), post], tool="openfoam", title="çözücü", owner={"app": "foamstudio"})
    assert wait_for(lambda: (case / "log.solver").is_file() and "Time = 3" in (case / "log.solver").read_text())
    dj.cancel(j, force=False, by="test")
    info = dj.wait(j, timeout=30)
    assert info.state == "cancelled", info
    rec = (case / "log.rec").read_text()
    assert rec.rstrip().endswith("End"), rec           # post adımı yarıda kesilmedi
    # zorla iptal post adımını da durdurur
    case2 = tmp_path / "case2"
    case2.mkdir()
    post2 = dj.Step("reconstruct", [PY, FT, "--util", "reconstructPar", "--delay", "60"], str(case2),
                    log=str(case2 / "log.rec"), role="post")
    j2 = dj.start_chain(case2, [solver_step(case2), post2], tool="openfoam", title="ç", owner={"app": "foamstudio"})
    assert wait_for(lambda: (case2 / "log.solver").is_file() and "Time = 3" in (case2 / "log.solver").read_text())
    dj.cancel(j2, force=False, by="test")
    assert wait_for(lambda: (case2 / "log.rec").is_file(), 20)
    time.sleep(0.6)
    assert dj.get(j2.job_dir).state == "stopping"     # post adımı sürüyor
    dj.cancel(j2, force=True, by="test")
    info2 = dj.wait(j2, timeout=15)
    assert info2.state == "cancelled" and info2.cancel_force


def test_second_pass_kill_matches_exact_case_path_and_image(tmp_path):
    """İkinci tur (MS-MPI yetimleri): yalnız TAM imaj adı + TAM vaka yolu + işten sonra başlamış süreç. Komşu vaka
    (case1 ↔ case10), başka imaj ve eski süreçler öldürülmez."""
    assert dj._path_in_cmdline("/w/case1", "solver -parallel -case /w/case1")
    assert dj._path_in_cmdline("/w/case1", 'solver -case "/w/case1" -x')
    assert dj._path_in_cmdline("/w/case1", "solver -dict /w/case1/system/d")
    assert not dj._path_in_cmdline("/w/case1", "solver -parallel -case /w/case10")
    assert not dj._path_in_cmdline("/w/case1", "solver -case /w/case1_ince")
    c1, c10 = tmp_path / "case1", tmp_path / "case10"
    c1.mkdir(), c10.mkdir()
    t0 = time.time()
    code = "import time\nwhile True: time.sleep(0.2)"
    procs = [subprocess.Popen([PY, "-c", code, "-case", str(c)], start_new_session=True) for c in (c1, c10)]
    try:
        time.sleep(0.3)
        img = dj.image_name(procs[0].pid)
        assert dj.kill_matching(("baska_cozucu",), str(c1), not_before=t0) == 0          # imaj tutmuyor
        assert dj.kill_matching((img,), str(c1), not_before=time.time() + 60) == 0       # işten önce başlamış
        assert procs[0].poll() is None and procs[1].poll() is None
        assert dj.kill_matching((img,), str(c1), not_before=t0) == 1
        procs[0].wait(10)
        time.sleep(0.2)
        assert procs[1].poll() is None                                                    # komşu vaka yaşıyor
    finally:
        for pr in procs:
            if pr.poll() is None:
                pr.kill()
            pr.wait(5)
