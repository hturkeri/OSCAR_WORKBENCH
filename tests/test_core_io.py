"""Kaydet/aç, arşiv (#15), günlük ve batch betik (#14), yeniden harfleme sonrası bağlantılar."""
import json
import os
import subprocess
import sys
from pathlib import Path

from core_support import *  # noqa: F401,F403

from workbench.core.journal import run_batch, run_script
from workbench.core.project import FORMAT, Project
from workbench.core.states import CellState

ROOT = Path(__file__).resolve().parents[1]


def build(prj):
    prj.add_system("geometry")
    prj.add_system("fluid_flow", pos=(300, 0))
    prj.set_cell_settings("B1", {"pcad": "g.pcad"})
    prj.add_system("fluid_flow", pos=(600, 0), share_from="B2")
    prj.add_system("oscar", pos=(900, 0), transfer_from="B2")
    prj.expose_parameter("B1", "x", "x", 3.0, "mm")
    prj.expose_parameter("B1", "y", "y", 0.0, direction="output")
    prj.add_derived_parameter("y3", "P2*3")
    prj.add_design_point({"P1": 5.0}, retain=True)
    return prj


def test_save_load_roundtrip(prj, upd, tmp_path):
    build(prj)
    upd.update_project()
    out_file = prj.cells["B1"].outputs["file"]
    assert out_file.startswith(str(prj.dir))
    path = prj.save()
    data = json.loads(path.read_text())
    assert data["format"] == FORMAT
    b1 = [c for c in data["cells"] if c["cid"] == prj.cells["B1"].cid][0]
    assert b1["outputs"]["file"].startswith("@files/dp0/")          # göreli yol
    assert (prj.dir / "journal.py").exists()
    q = Project.load(path)
    assert q.summary() == prj.summary()
    assert q.cells["B1"].outputs["file"] == out_file
    assert q.parameters["P3"].expression == "P2*3" and q.parameters["P2"].value == 2.0
    assert [d.name for d in q.design_points] == ["DP0", "DP1"] and q.get_design_point("DP1").retain
    assert {l.id: (l.kind, l.src, l.dst) for l in q.links.values()} == \
        {l.id: (l.kind, l.src, l.dst) for l in prj.links.values()}
    assert q.expose_parameter("A1", "k", "k", 1).id == "P4"   # sayaç korunur
    # farklı kaydet: _files kopyalanır, yollar yeni dizine taşınır
    p2 = prj.save(tmp_path / "sub" / "kopya.wbpj")
    assert prj.dir == tmp_path / "sub" / "kopya_files"
    assert prj.cells["B1"].outputs["file"].startswith(str(prj.dir)) and Path(prj.cells["B1"].outputs["file"]).exists()
    assert Project.load(p2).cells["B1"].outputs["file"] == prj.cells["B1"].outputs["file"]


def test_unsaved_project_save(tmp_path):
    p = Project()
    p.add_system("geometry")
    (p.cell_dir("A1") / "a.txt").write_text("x")
    with __import__("pytest").raises(ValueError):
        p.save()
    p.save(tmp_path / "yeni")
    assert (tmp_path / "yeni.wbpj").exists()
    assert (tmp_path / "yeni_files" / "dp0" / "Geom" / "geometry" / "a.txt").exists()


def test_archive_restore(prj, upd, tmp_path):
    build(prj)
    upd.update_project()
    z = prj.archive(tmp_path / "arsiv.wbpz")
    assert z.exists()
    q = Project.restore(z, tmp_path / "acilan")
    assert q.path == (tmp_path / "acilan" / "test.wbpj").resolve()
    assert q.summary() == prj.summary()
    f = Path(q.cells["B1"].outputs["file"])
    assert f.exists() and str(f).startswith(str(tmp_path / "acilan"))


def test_relettering_keeps_links_after_reload(prj, tmp_path):
    build(prj)
    before = {(l.kind, prj._ref_display(l.src_ref)) for l in prj.links.values()}
    prj.delete_system("A")
    assert list(prj.systems) == ["A", "B", "C"]
    assert prj.systems["B"].cells == ["A1", "A2", "B3", "B4", "B5"]
    kinds = sorted((l.kind, l.src, l.dst) for l in prj.links.values())
    assert ("share", "A2", "B") in kinds and ("transfer", "A2", "C1") in kinds and ("param", "A1", "PARAMS") in kinds
    assert prj.parameters["P1"].owner == "A1"
    q = Project.load(prj.save())
    assert sorted((l.kind, l.src, l.dst) for l in q.links.values()) == kinds
    assert before


def test_journal_lines_and_replay(prj, upd, tmp_path):
    build(prj)
    lines = prj.journal.lines
    assert lines[0].startswith("wb.save(path=")
    assert lines[1] == "sysA = wb.add_system('geometry')"
    assert "sysC = wb.add_system('fluid_flow', pos=(600, 0), share_from='B2')" in lines
    assert "sysD = wb.add_system('oscar', pos=(900, 0), transfer_from='B2')" in lines
    assert "p1 = wb.expose_parameter('B1', 'x', 'x', 3.0, unit='mm')" in lines
    # iç içe çağrılar tek satır
    prj.transfer_to_new("B2", "oscar")
    assert prj.journal.lines[-1] == "sysE = wb.transfer_to_new('B2', 'oscar')"
    script = tmp_path / "j.py"
    script.write_text("\n".join(l for l in prj.journal.lines if "save(" not in l))
    q = Project()
    run_script(script, q, Updater(q, reg_factory()))
    assert q.summary() == prj.summary()


def reg_factory():
    from fake_engines import FakeRegistry
    return FakeRegistry()


def test_run_script_api(tmp_path, reg):
    script = tmp_path / "s.py"
    script.write_text(
        "a = wb.add_system('geometry')\n"
        "wb.set_cell_settings('A1', {'pcad': 'g.pcad'})\n"
        "p = wb.expose_parameter('A1', 'x', 'x', 1.0)\n"
        "wb.expose_parameter('A1', 'y', 'y', 0.0, direction='output')\n"
        "set_parameter('P1', 5.0)\n"
        "assert update_project()\n"
        f"save({str(tmp_path / 'b.wbpj')!r})\n")
    prj = Project()
    run_script(script, prj, Updater(prj, reg))
    assert prj.parameters["P2"].value == 10.0
    q = Project.load(tmp_path / "b.wbpj")
    assert q.cells["A1"].state == CellState.UP_TO_DATE


def test_batch_cli(tmp_path):
    script = tmp_path / "batch.py"
    out = tmp_path / "out.wbpj"
    script.write_text(
        "wb.add_system('fluid_flow')\n"
        "wb.set_cell_settings('A1', {'pcad': 'g.pcad'})\n"
        "wb.expose_parameter('A1', 'x', 'x', 4.0)\n"
        "wb.expose_parameter('A1', 'y', 'y', 0.0, direction='output')\n"
        "ok = update_project()\n"
        "print('SONUC', ok, wb.parameters['P2'].value)\n"
        f"save({str(out)!r})\n")
    env = dict(os.environ, MTAGWB_ENGINE_FACTORY="fake_engines:make_registry",
               PYTHONPATH=os.pathsep.join([str(ROOT / "tests"), str(ROOT)]))
    r = subprocess.run([sys.executable, str(ROOT / "run_workbench.py"), "-B", "-R", str(script)],
                       capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "SONUC True 5.0" in r.stdout
    # var olan projeyle ikinci batch
    s2 = tmp_path / "b2.py"
    s2.write_text("set_parameter('P1', 2.0)\nupdate_project()\nprint('Y', wb.parameters['P2'].value)\nsave()\n")
    r = subprocess.run([sys.executable, str(ROOT / "run_workbench.py"), "-B", "-R", str(s2), str(out)],
                       capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Y 1.0" in r.stdout
    assert "set_parameter('P1', 2.0)" in (tmp_path / "out_files" / "journal.py").read_text()


def test_batch_errors(tmp_path, capsys):
    bad = tmp_path / "bad.py"
    bad.write_text("raise RuntimeError('kötü')\n")
    import io
    buf = io.StringIO()
    assert run_batch(bad, out=buf) == 1 and "kötü" in buf.getvalue()
    r = subprocess.run([sys.executable, str(ROOT / "run_workbench.py"), "-B"], capture_output=True, text=True)
    assert r.returncode == 2 and "-R" in r.stderr
