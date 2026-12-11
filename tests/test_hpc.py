"""Çalıştırma konumu (seri / paralel / HPC-SSH): profil, parola, iş betiği ve yerel sshd ile uçtan uca HPC koşusu.

Uçtan uca testler bu makinede geçici bir sshd (anahtar kimlik doğrulaması, rastgele port) açar; sshd ya da paramiko
yoksa atlanır. "Küme" bu makinedir: polyMesher / OpenFOAM araçları sahte Python betikleridir.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_engines_common import CellType, make_cell, make_ctx, settings, stub_fgmengine, write_exe  # noqa: E402

from workbench.core import hpc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BUNDLED_SOLVER = ROOT / "bilesenler" / "oscar"


# ------------------------------------------------------------------------------------------ birim
def test_run_location_defaults_and_legacy():
    assert hpc.run_location({}, None) == ("serial", 1)
    assert hpc.run_location({"nprocs": 4}, None) == ("parallel", 4)          # eski proje: nprocs>1 = paralel
    assert hpc.run_location({"nprocs": 4, "run_mode": "serial"}, None) == ("serial", 1)
    assert hpc.run_location({"run_mode": "hpc", "nprocs": 64}, None) == ("hpc", 64)
    assert hpc.run_location({"run_mode": "hpc", "nprocs": 8}, {"nprocs": 32.0}) == ("hpc", 32)   # DP parametresi
    assert hpc.run_location({}, None, default_mode="parallel", default_n=0) == ("parallel", 0)  # polyMesher eski davranış
    assert hpc.run_location({"run_mode": "bilinmez"}, None) == ("serial", 1)
    assert "tüm çekirdekler" in hpc.describe("parallel", 0)
    assert "u@h" in hpc.describe("hpc", 8, hpc.HpcProfile(host="h", user="u"))


def test_profile_roundtrip_never_stores_password():
    st = settings(extra={})
    p = hpc.HpcProfile(host="10.0.0.5", user="hasret", port=2222, scheduler="slurm", nodes=2, mesher_mpi=True)
    hpc.save_profile(st, p)
    assert "password" not in st.extra["hpc"]
    q = hpc.load_profile(st)
    assert q == p and q.label() == "hasret@10.0.0.5:2222"
    q2 = hpc.HpcProfile.from_dict({"host": "h", "user": "u", "password": "GIZLI", "port": "22", "nodes": "x",
                                   "mesher_mpi": "evet"})
    assert not hasattr(q2, "password") and q2.port == 22 and q2.nodes == 1 and q2.mesher_mpi is True
    assert hpc.HpcProfile().validate() and not q2.validate()


def test_password_session_fallback(monkeypatch):
    monkeypatch.setattr(hpc, "_keyring", lambda: None)
    hpc.forget_session_passwords()
    assert hpc.get_password("H", "u") is None
    assert hpc.set_password("H", "u", "pw", remember=True) == "session"     # anahtar zinciri yok: yalnız bellek
    assert hpc.get_password("h ", "u") == "pw"
    assert hpc.set_password("h", "u", "", remember=False) == "none" and hpc.get_password("h", "u") is None


def test_password_keyring(monkeypatch):
    store = {}

    class KR:
        def get_password(self, s, k):
            return store.get((s, k))

        def set_password(self, s, k, v):
            store[(s, k)] = v

        def delete_password(self, s, k):
            store.pop((s, k), None)
    monkeypatch.setattr(hpc, "_keyring", lambda: KR())
    hpc.forget_session_passwords()
    assert hpc.set_password("hpc", "u", "pw", remember=True) == "keyring"
    assert store == {(hpc.KEYRING_SERVICE, "u@hpc"): "pw"}
    hpc.forget_session_passwords()
    assert hpc.get_password("hpc", "u") == "pw"
    assert hpc.set_password("hpc", "u", "pw2", remember=False) == "session" and not store


def test_job_scripts():
    from workbench.engines import remote
    p = hpc.HpcProfile(host="h", user="u", queue="short", account="prj", walltime="02:00:00", nodes=2,
                       extra_directives="#SBATCH --exclusive\n", env_setup="module load openmpi\nsource /x/bashrc")
    s = remote.job_script(p, "slurm", "/home/u/wb/a b", "simpleFoam", nprocs=64, job_name="wb cozum")
    lines = s.splitlines()
    assert lines[0] == "#!/bin/bash"
    for d in ("#SBATCH -J wb_cozum", "#SBATCH -N 2", "#SBATCH -n 64", "#SBATCH -t 02:00:00", "#SBATCH -p short",
              "#SBATCH -A prj", "#SBATCH --exclusive", "#SBATCH -o wb_sched.out"):
        assert d in lines, d
    assert "cd '/home/u/wb/a b' || exit 97" in lines
    assert lines.index("  module load openmpi") < lines.index("  simpleFoam")
    assert ") > wb_run.log 2>&1" in lines and any("wb_exit" in l for l in lines[-4:])
    s = remote.job_script(p, "slurm", "/d", "pm", nprocs=16, job_name="ag", mpi=False, omp_threads=16)
    assert "#SBATCH -c 16" in s and "#SBATCH -n 1" in s and "export OMP_NUM_THREADS=16" in s
    s = remote.job_script(p, "pbs", "/d", "x", nprocs=10, job_name="j")
    assert "#PBS -l select=2:ncpus=5:mpiprocs=5" in s and "#PBS -q short" in s and "#PBS -l walltime=02:00:00" in s
    assert "#SBATCH --exclusive" in s           # ek yönergeler olduğu gibi
    s = remote.job_script(p, "none", "/d", "x", nprocs=4, job_name="j")
    assert "#SBATCH" not in s and "#PBS" not in s
    assert remote.mpi_launch(p, 8, "a -parallel") == "mpirun -np 8 a -parallel"
    p.mpirun = "srun --mpi=pmix"
    assert remote.mpi_launch(p, 8, "a") == "srun --mpi=pmix -n 8 a"


def test_mesher_thread_settings():
    from workbench.engines import mesher_cfg as mc
    from workbench.engines.mesh_polymesher import PolyMesherEngine as E
    base = ["scale 0.001", "threads 0"]
    assert E._apply_threads(base, "serial", 1) == (["scale 0.001", "threads 1"], 1)
    assert E._apply_threads(base, "parallel", 6) == (["scale 0.001", "threads 6"], 6)
    assert E._apply_threads(base, "parallel", 0) == (base, None)              # tüm çekirdekler: şablon olduğu gibi
    lines, omp = E._apply_threads(base, "hpc", 32, hpc.HpcProfile())
    assert mc.get_key(lines, "threads") == ["32"] and omp == 32
    lines, omp = E._apply_threads(base, "hpc", 32, hpc.HpcProfile(mesher_mpi=True))
    assert mc.get_key(lines, "threads") == ["1"] and omp == 1


def test_safe_extract_rejects_escape(tmp_path):
    from workbench.engines import remote
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        data = b"x"
        ti = tarfile.TarInfo("../kacak.txt")
        ti.size = 1
        tf.addfile(ti, io.BytesIO(data))
    buf.seek(0)
    with tarfile.open(fileobj=buf, mode="r:gz") as tf, pytest.raises(remote.RemoteError):
        remote._safe_extract(tf, tmp_path / "d")
    assert not (tmp_path / "kacak.txt").exists()


def test_missing_profile_is_clear_error(tmp_path):
    from workbench.engines.remote import RemoteError, connect_for
    with pytest.raises(RemoteError, match="Çalıştırma Konumu"):
        connect_for(settings(extra={}), print)


# ------------------------------------------------------------------------------------------ yerel sshd
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def sshd(tmp_path_factory):
    paramiko = pytest.importorskip("paramiko")
    exe = shutil.which("sshd") or ("/usr/sbin/sshd" if os.path.exists("/usr/sbin/sshd") else None)
    if not exe:
        pytest.skip("sshd yok")
    d = tmp_path_factory.mktemp("sshd")
    host = paramiko.RSAKey.generate(2048)
    host.write_private_key_file(str(d / "host_rsa"))
    user = paramiko.RSAKey.generate(2048)
    user.write_private_key_file(str(d / "id_rsa"))
    (d / "authorized_keys").write_text(f"{user.get_name()} {user.get_base64()}\n")
    for f in ("host_rsa", "id_rsa", "authorized_keys"):
        os.chmod(d / f, 0o600)
    port = _free_port()
    cfg = d / "sshd_config"
    cfg.write_text(f"Port {port}\nListenAddress 127.0.0.1\nHostKey {d / 'host_rsa'}\nPidFile {d / 'sshd.pid'}\n"
                   f"AuthorizedKeysFile {d / 'authorized_keys'}\nPasswordAuthentication no\nPubkeyAuthentication yes\n"
                   "KbdInteractiveAuthentication no\nStrictModes no\nUsePAM no\nPermitRootLogin yes\n"
                   "Subsystem sftp internal-sftp\nLogLevel ERROR\n")
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        os.makedirs("/run/sshd", exist_ok=True)
    proc = subprocess.Popen([exe, "-D", "-e", "-f", str(cfg)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    t0 = time.time()
    ok = False
    while time.time() - t0 < 10 and proc.poll() is None:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                ok = True
                break
        except OSError:
            time.sleep(0.1)
    if not ok:
        out = proc.stdout.read().decode() if proc.poll() is not None else ""
        proc.kill()
        pytest.skip(f"sshd başlatılamadı: {out[:200]}")
    import getpass
    yield {"port": port, "key": str(d / "id_rsa"), "user": getpass.getuser(), "dir": d}
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


def hpc_settings(sshd, tmp_path, **kw) -> dict:
    prof = hpc.HpcProfile(host="127.0.0.1", port=sshd["port"], user=sshd["user"], auth="key", key_path=sshd["key"],
                          remote_root=str(tmp_path / "kume"), scheduler="none", poll_seconds=0.3, **kw)
    return {"hpc": prof.to_dict()}


@pytest.fixture
def cfgdir(tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "cfg" / "settings.json"))
    return tmp_path / "cfg"


def test_connection_and_host_key_pinning(sshd, tmp_path, cfgdir):
    from workbench.engines import remote
    prof = hpc.HpcProfile.from_dict(hpc_settings(sshd, tmp_path)["hpc"])
    msgs = []
    info = remote.test_connection(prof, None, log=msgs.append)
    assert "cpu:" in info and "yazılabilir" in info and (tmp_path / "kume").is_dir()
    assert any("ilk kez" in m for m in msgs) and (cfgdir / "known_hosts").is_file()
    msgs.clear()
    remote.test_connection(prof, None, log=msgs.append)
    assert not any("ilk kez" in m for m in msgs)                 # ikinci kez: kayıtlı anahtar
    # sunucu anahtarı değişti -> reddet
    import paramiko
    kh = cfgdir / "known_hosts"
    other = paramiko.RSAKey.generate(1024)
    name = f"[127.0.0.1]:{sshd['port']}"
    kh.write_text(f"{name} ssh-rsa {other.get_base64()}\n")
    with pytest.raises(remote.RemoteError, match="DEĞİŞMİŞ"):
        remote.test_connection(prof, None)
    kh.unlink()
    bad = hpc.HpcProfile.from_dict({**prof.to_dict(), "auth": "password"})
    with pytest.raises(remote.RemoteError, match="parola yok"):
        remote.test_connection(bad, None)


def test_mesher_on_hpc(sshd, tmp_path, cfgdir):
    from test_engines_mesher import POLY, geometry_cell
    from workbench.engines.mesh_polymesher import PolyMesherEngine
    local = tmp_path / "pm_yerel"
    write_exe(local / "polyMesher", POLY)              # yerel: yalnız --list (yüz listesi)
    kume = tmp_path / "pm_kume"
    write_exe(kume / "polyMesher", POLY + "\nimport os\nprint('OMP', os.environ.get('OMP_NUM_THREADS'))\n")
    cell = make_cell("A3", CellType.MESH, settings={"run_mode": "hpc", "nprocs": 6})
    st = settings(mesher_dir=str(local), extra=hpc_settings(sshd, tmp_path, polymesher=str(kume / "polyMesher")))
    ctx = make_ctx(cell, tmp_path / "proj" / "dp0" / "A3", inputs=[geometry_cell(tmp_path)], tool_settings=st)
    r = PolyMesherEngine().update(ctx)
    assert r.ok, r.message + "\n" + "\n".join(ctx.lines[-30:])
    lc = [json.loads(l) for l in (local / "calls.jsonl").read_text().splitlines()]
    kc = [json.loads(l) for l in (kume / "calls.jsonl").read_text().splitlines()]
    assert all(c["argv"][0].startswith("--") for c in lc)            # yerelde yalnız --list/--version: ağ ÜRETİLMEDİ
    assert kc[-1]["argv"] == [".pm_stage/mesh.cfg"] and kc[-1]["cwd"].startswith(str(tmp_path / "kume"))
    assert "threads 6" in (kume / "last.cfg").read_text().splitlines()
    assert r.outputs["cells"] == 6200 and os.path.isdir(r.outputs["foam_case"]) and os.path.isfile(r.outputs["fluent_msh"])
    assert str(tmp_path / "proj") in r.outputs["foam_case"]
    assert "OMP 6" in ctx.lines and any("HPC:" in l for l in ctx.lines)
    assert "RESULT: mesh valid" in (tmp_path / "proj" / "dp0" / "A3" / "polyMesher.log").read_text()


def test_mesher_local_serial_and_parallel(tmp_path):
    from test_engines_mesher import POLY, geometry_cell
    from workbench.engines.mesh_polymesher import PolyMesherEngine
    local = tmp_path / "pm"
    write_exe(local / "polyMesher", POLY + "\nimport os\nprint('OMP', os.environ.get('OMP_NUM_THREADS'))\n")
    for mode, n, want, omp in (("serial", 8, "threads 1", "1"), ("parallel", 3, "threads 3", "3")):
        cell = make_cell("A3", CellType.MESH, settings={"run_mode": mode, "nprocs": n})
        ctx = make_ctx(cell, tmp_path / mode, inputs=[geometry_cell(tmp_path)], tool_settings=settings(mesher_dir=str(local)))
        r = PolyMesherEngine().update(ctx)
        assert r.ok, r.message
        assert want in (local / "last.cfg").read_text().splitlines() and f"OMP {omp}" in ctx.lines


FAKE_MPIRUN = '''
import os, sys
a = sys.argv[1:]
i = a.index("-np")
os.execvp(a[i + 2], a[i + 2:])
'''


@pytest.mark.skipif(not (BUNDLED_SOLVER / "GUI" / "foamstudio" / "core" / "model.py").is_file(),
                    reason="gömülü OSCAR yok")
@pytest.mark.parametrize("nprocs", [1, 3])
def test_solution_on_hpc(sshd, tmp_path, cfgdir, monkeypatch, nprocs):
    """Kurulum vakası kümeye yüklenir, (paralelde decomposePar + mpirun + reconstructPar) çözülür, sonuç indirilir.
    Yerel OpenFOAM YOK: çözüm yine de çalışmalı."""
    import test_engines_oscar as to
    from workbench.engines.setup_oscar import OscarSetupEngine
    from workbench.engines.solution_oscar import OscarSolutionEngine
    stub_fgmengine()
    monkeypatch.setattr(to, "SOLVER", BUNDLED_SOLVER)
    # yerel çözücü dizini: kurulum için (FoamStudio çekirdeği + Windows çalışma zamanı taklidi)
    sd = tmp_path / "solver"
    (sd / "GUI").mkdir(parents=True)
    os.symlink(BUNDLED_SOLVER / "GUI" / "foamstudio", sd / "GUI" / "foamstudio")
    root = sd / "openfoam"
    (root / "etc").mkdir(parents=True)
    (root / "bin").mkdir()
    (root / "bin" / "libOpenFOAM.dll").write_text("")
    for app in ("simpleFoam", "decomposePar", "reconstructPar"):
        write_exe(root / "bin" / f"{app}.exe", to.FOAM_APP)
    tset = settings(solver_dir=str(sd), solver_python=sys.executable, mesher_dir=str(tmp_path / "pm"))
    setup = make_cell("A4", CellType.SETUP)
    sctx = make_ctx(setup, tmp_path / "A4", inputs=[to.mesh_cell(tmp_path)], tool_settings=tset)
    r = OscarSetupEngine().update(sctx)
    assert r.ok, r.message
    setup.outputs = r.outputs
    # "küme": Linux adlı sahte araçlar + mpirun; yerel çalışma zamanı kaldırılır
    kb = tmp_path / "kume_bin"
    for app in ("simpleFoam", "decomposePar", "reconstructPar", "renumberMesh"):
        write_exe(kb / app, to.FOAM_APP)
    write_exe(kb / "mpirun", FAKE_MPIRUN)
    shutil.rmtree(root)
    ext = hpc_settings(sshd, tmp_path, env_setup=f"export PATH={kb}:$PATH")
    tset2 = settings(solver_dir=str(sd), solver_python=sys.executable, mesher_dir=str(tmp_path / "pm"),
                     foam_root=str(tmp_path / "yok"), extra=ext)
    cell = make_cell("A5", CellType.SOLUTION, settings={"run_mode": "hpc", "nprocs": nprocs})
    ctx = make_ctx(cell, tmp_path / "A5", inputs=[setup], params={"iterations": 6}, tool_settings=tset2)
    eng = OscarSolutionEngine()
    assert eng.validate(ctx) == []
    r = eng.update(ctx)
    assert r.ok, r.message + "\n" + "\n".join(ctx.lines[-40:])
    case = tmp_path / "A5" / "case"
    assert r.outputs["latest_time"] == "6" and (case / "6" / "U").is_file()
    assert r.outputs["converged"] is True and r.out_params["iterations_done"] == 6.0
    assert (case / "log.simpleFoam").is_file()
    tools = [json.loads(l)["tool"] for l in (kb / "calls.jsonl").read_text().splitlines()]
    if nprocs > 1:
        assert tools[0] == "decomposePar" and "simpleFoam" in tools and tools[-1] == "reconstructPar"
        assert not list(case.glob("processor*"))          # işlemci dizinleri indirilmez
    else:
        assert tools == ["simpleFoam"]
    cd = (case / "system" / "controlDict").read_text()
    assert ".dll" not in cd                               # küme vakası Linux kitaplık adlarıyla yazıldı


def test_hpc_cancel_kills_remote_job(sshd, tmp_path, cfgdir):
    from workbench.engines import remote
    ev = threading.Event()
    lines: list[str] = []
    cell = make_cell("A9", CellType.SOLUTION)
    ctx = make_ctx(cell, tmp_path / "A9", tool_settings=settings(extra=hpc_settings(sshd, tmp_path)), cancel=ev)
    (tmp_path / "A9").mkdir()
    (tmp_path / "A9" / "girdi.txt").write_text("x")
    marker = tmp_path / "uzun_surdu"

    def stop():
        t0 = time.time()
        while time.time() - t0 < 20 and not any("basladi" in l for l in lines):
            time.sleep(0.1)
        ev.set()
    threading.Thread(target=stop, daemon=True).start()
    rc = remote.run_on_hpc(ctx, kind="iptal", local_dir=tmp_path / "A9", upload=["girdi.txt"],
                           body=f"echo basladi; sleep 30; touch {marker}", download=["girdi.txt"], nprocs=1,
                           sink=lines.append)
    assert rc == remote.RC_CANCELLED and "basladi" in lines
    time.sleep(1.0)
    assert not marker.exists()


def test_hpc_failure_downloads_logs(sshd, tmp_path, cfgdir):
    from workbench.engines import remote
    d = tmp_path / "B1"
    d.mkdir()
    (d / "a.txt").write_text("x\n")
    ctx = make_ctx(make_cell("B1", CellType.SOLUTION), d, tool_settings=settings(extra=hpc_settings(sshd, tmp_path)))
    lines: list[str] = []
    rc = remote.run_on_hpc(ctx, kind="hata", local_dir=d, upload=["a.txt"], body="cat a.txt; echo bozuk >&2; exit 7",
                           download=["yok"], nprocs=1, sink=lines.append, download_on_failure=(remote.RUN_LOG,))
    assert rc == 7 and "bozuk" in lines and "x" in lines
    assert "bozuk" in (d / remote.RUN_LOG).read_text()


# ------------------------------------------------------------------------------------------ arayüz
def test_run_location_menu_and_dialog(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from test_ui_schematic import find_action, fluid, keep
    from workbench.app import create_app
    from workbench.engines import default_registry
    from workbench.ui.icons import norm_type
    from workbench.ui.mainwindow import MainWindow
    create_app([])
    monkeypatch.setenv("MTAGWB_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setattr(hpc, "_keyring", lambda: None)
    hpc.forget_session_passwords()
    w = MainWindow(engines=default_registry(fake=True))
    w.confirm = False
    fluid(w)
    p = w.controller.project
    mesh = next(c.uid for c in p.cells.values() if norm_type(c.type) == "mesh")
    sol = next(c.uid for c in p.cells.values() if norm_type(c.type) == "solution")
    geo = next(c.uid for c in p.cells.values() if norm_type(c.type) == "geometry")
    find_action(keep(w.scene.cell_menu(mesh)), "act_run_location")
    find_action(keep(w.scene.cell_menu(sol)), "act_run_location")
    with pytest.raises(Exception):
        find_action(keep(w.scene.cell_menu(geo)), "act_run_location")
    # 2) paralel, 6 işlemci
    dlg = w.run_location(sol, exec_=False)
    assert dlg.rb_serial.isChecked() and not dlg.box.isEnabled()
    dlg.rb_par.setChecked(True)
    dlg.sp_local.setValue(6)
    w.apply_run_location(sol, dlg)
    assert p.cells[sol].settings["run_mode"] == "parallel" and p.cells[sol].settings["nprocs"] == 6
    # 3) HPC: IP, kullanıcı, parola
    dlg = w.run_location(sol, exec_=False)
    assert dlg.rb_par.isChecked() and dlg.sp_local.value() == 6
    dlg.rb_hpc.setChecked(True)
    assert dlg.box.isEnabled()
    dlg.ed_host.setText("10.1.2.3")
    dlg.ed_user.setText("hasret")
    dlg.ed_pw.setText("Gizli!123")
    dlg.sp_hpc.setValue(128)
    w.apply_run_location(sol, dlg)
    assert p.cells[sol].settings == {**p.cells[sol].settings, "run_mode": "hpc", "nprocs": 128}
    saved = (tmp_path / "settings.json").read_text(encoding="utf-8")
    assert "10.1.2.3" in saved and "Gizli!123" not in saved                 # parola dosyaya yazılmaz
    assert hpc.get_password("10.1.2.3", "hasret") == "Gizli!123"            # oturum belleğinde
    import json as _j
    assert "Gizli" not in _j.dumps(p.cells[sol].settings)
    # polyMesher: varsayılan paralel / tüm çekirdekler, seri seçilebilir
    dlg = w.run_location(mesh, exec_=False)
    assert dlg.rb_par.isChecked() and dlg.sp_local.value() == 0 and dlg.ed_host.text() == "10.1.2.3"
    assert dlg.ed_pw.text() == "Gizli!123"
    dlg.rb_serial.setChecked(True)
    w.apply_run_location(mesh, dlg)
    assert p.cells[mesh].settings["run_mode"] == "serial"
    # özellikler paneli konumu gösterir
    w.props.show_item("cell", sol)
    from PySide6.QtWidgets import QTreeWidgetItemIterator
    it = QTreeWidgetItemIterator(w.props.tree)
    rows = {}
    while it.value():
        rows[it.value().text(0)] = it.value().text(1)
        it += 1
    assert rows["Çalıştırma konumu"].startswith("HPC: hasret@10.1.2.3, 128 işlemci")
    hpc.forget_session_passwords()
    w.close()


FAKE_SBATCH = '''#!/bin/bash
# sahte sbatch: betiği arka planda çalıştırır, iş no = süreç no; #SBATCH satırlarını kaydeder
grep '^#SBATCH' "$1" > "$(dirname "$(readlink -f "$0")")/son_sbatch.txt"
setsid nohup bash "$1" > wb_sched.out 2>&1 < /dev/null &
echo "Submitted batch job $!"
'''
FAKE_SQUEUE = '''#!/bin/bash
# squeue -h -j ID -o %T
id=""; while [ $# -gt 0 ]; do [ "$1" = "-j" ] && id="$2"; shift; done
if kill -0 "$id" 2>/dev/null; then echo RUNNING; else echo "slurm_load_jobs error: Invalid job id specified" >&2; exit 1; fi
'''
FAKE_SCANCEL = '''#!/bin/bash
echo "$1" >> "$(dirname "$(readlink -f "$0")")/scancel.txt"
kill -TERM -- -"$1" 2>/dev/null
'''


@pytest.fixture
def fake_slurm(tmp_path):
    """sbatch/squeue/scancel taklidi /usr/local/bin'de (iş betiği 'bash -lc' ile çağrıldığından PATH'te olmalı)."""
    dst = Path("/usr/local/bin")
    if not (hasattr(os, "geteuid") and os.geteuid() == 0 and os.access(dst, os.W_OK)):
        pytest.skip("sahte Slurm için /usr/local/bin yazılabilir olmalı (root)")
    if any((dst / n).exists() for n in ("sbatch", "squeue", "scancel")):
        pytest.skip("gerçek Slurm kurulu")
    d = tmp_path / "slurm"
    d.mkdir()
    made = []
    for n, body in (("sbatch", FAKE_SBATCH), ("squeue", FAKE_SQUEUE), ("scancel", FAKE_SCANCEL)):
        (d / n).write_text(body)
        (d / n).chmod(0o755)
        os.symlink(d / n, dst / n)
        made.append(dst / n)
    yield d
    for m in made:
        m.unlink()


def test_slurm_auto_detect_submit_and_cancel(sshd, tmp_path, cfgdir, fake_slurm):
    from workbench.engines import remote
    d = tmp_path / "S1"
    d.mkdir()
    (d / "a.txt").write_text("merhaba\n")
    ext = hpc_settings(sshd, tmp_path, queue="genel", walltime="01:00:00")
    ext["hpc"]["scheduler"] = "auto"
    ctx = make_ctx(make_cell("S1", CellType.SOLUTION), d, tool_settings=settings(extra=ext))
    lines: list[str] = []
    rc = remote.run_on_hpc(ctx, kind="slurm", local_dir=d, upload=["a.txt"], body="cat a.txt > b.txt; cat b.txt",
                           download=["b.txt"], nprocs=32, sink=lines.append)
    assert rc == 0 and "merhaba" in lines and (d / "b.txt").read_text() == "merhaba\n"
    assert any("Slurm" in l and "otomatik" in l for l in ctx.lines)
    assert any(l.startswith("İş gönderildi") and "slurm" in l for l in ctx.lines)
    sb = (fake_slurm / "son_sbatch.txt").read_text().splitlines()
    assert "#SBATCH -n 32" in sb and "#SBATCH -p genel" in sb and "#SBATCH -t 01:00:00" in sb
    # iptal -> scancel
    ev = threading.Event()
    ctx2 = make_ctx(make_cell("S2", CellType.SOLUTION), d, tool_settings=settings(extra=ext), cancel=ev)
    got: list[str] = []

    def stop():
        t0 = time.time()
        while time.time() - t0 < 20 and "basladi" not in got:
            time.sleep(0.1)
        ev.set()
    threading.Thread(target=stop, daemon=True).start()
    rc = remote.run_on_hpc(ctx2, kind="slurm2", local_dir=d, upload=["a.txt"], body="echo basladi; sleep 30",
                           download=["a.txt"], nprocs=4, sink=got.append)
    assert rc == remote.RC_CANCELLED and (fake_slurm / "scancel.txt").read_text().strip().isdigit()
