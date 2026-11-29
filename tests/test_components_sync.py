"""Bileşenlerin kendiliğinden güncellenmesi / persistCAD artımlı derlemesi (MSYS2 bash taklidiyle)."""
import os
import time
from types import SimpleNamespace as NS

import pytest

from workbench.core import components_sync as cs


@pytest.fixture
def tree(tmp_path, monkeypatch):
    root = tmp_path / "wb"
    (root / "bilesenler" / "persistcad" / "bin").mkdir(parents=True)
    (root / "bilesenler" / "polymesher").mkdir(parents=True)
    monkeypatch.setenv("MTAGWB_APP_ROOT", str(root))
    dl = tmp_path / "Downloads"
    pc = dl / "designLoop" / "components" / "persistcad"
    (pc / "src" / "model").mkdir(parents=True)
    (pc / "build-clang64" / "bin").mkdir(parents=True)
    (pc / "build-clang64" / "build.ninja").write_text("")
    exe = "" if os.name != "nt" else ".exe"
    for t in cs.PC_TARGETS:
        (pc / "build-clang64" / "bin" / (t + exe)).write_text("eski")
    old = time.time() - 100
    for f in (pc / "build-clang64" / "bin").iterdir():
        os.utime(f, (old, old))
    (pc / "src" / "model" / "Regen.cpp").write_text("// yeni")
    pm = dl / "Claude_Mesher_BL"
    (pm / "pmgui").mkdir(parents=True)
    (pm / "pmgui" / "a.py").write_text("x=1")
    (pm / "yedek_v30").mkdir()
    (pm / "yedek_v30" / "eski.py").write_text("")
    (pm / ".venv").mkdir()
    (pm / ".venv" / "big").write_text("")
    msys = tmp_path / "msys64" / "usr" / "bin"
    msys.mkdir(parents=True)
    bash = msys / ("bash.exe" if os.name == "nt" else "bash")
    # sahte bash: ninja yerine hedef exe'leri "yeni" yapar
    bash.write_text("#!/bin/sh\nfor t in " + " ".join(cs.PC_TARGETS) +
                    f"; do echo yeni > build-clang64/bin/$t{exe}; done\necho ninja: tamam\n")
    bash.chmod(0o755)
    settings = NS(extra={"persistcad_dev_dir": str(pc), "mesher_dev_dir": str(pm),
                         "solver_dev_dir": str(tmp_path / "yok"), "msys_dir": str(tmp_path / "msys64")})
    return NS(root=root, pc=pc, pm=pm, settings=settings, exe=exe)


@pytest.mark.skipif(os.name == "nt", reason="sahte bash betiği POSIX")
def test_build_and_copy(tree):
    logs = []
    assert cs.persistcad_needs_build(tree.pc)
    rep = cs.sync_components(tree.settings, lambda lv, t: logs.append(t))
    assert rep.built and rep.ok, logs
    assert (tree.root / "bilesenler" / "persistcad" / "bin" / ("persistcad_runner" + tree.exe)).read_text().strip() == "yeni"
    assert (tree.root / "bilesenler" / "persistcad" / "src" / "model" / "Regen.cpp").is_file()
    pmb = tree.root / "bilesenler" / "polymesher"
    assert (pmb / "pmgui" / "a.py").is_file() and not (pmb / "yedek_v30").exists() and not (pmb / ".venv").exists()
    assert not cs.persistcad_needs_build(tree.pc)
    rep2 = cs.sync_components(tree.settings, lambda lv, t: None)       # ikinci kez: iş yok
    assert not rep2.built and sum(rep2.copied.values()) == 0


def test_missing_dev_dirs_are_skipped(tmp_path, monkeypatch):
    monkeypatch.setenv("MTAGWB_APP_ROOT", str(tmp_path))
    s = NS(extra={"persistcad_dev_dir": str(tmp_path / "a"), "mesher_dev_dir": str(tmp_path / "b"),
                  "solver_dev_dir": str(tmp_path / "c")})
    rep = cs.sync_components(s, lambda lv, t: None)
    assert rep.ok and not rep.built and rep.copied == {}
