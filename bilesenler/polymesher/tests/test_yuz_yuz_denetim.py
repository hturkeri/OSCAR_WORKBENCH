"""Yüz-yüz topoloji denetimi (pm_facecheck.hpp, OpenFOAM checkFaceFaces kuralları): C++ birim testleri ve backend [FACECHECK] satırı."""
import os
import re
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND = os.path.join(ROOT, "polyMesher")


@pytest.mark.parametrize("omp", [False, True])
def test_cpp_birim_testleri(tmp_path, omp):
    exe = tmp_path / "facecheck_tests"
    cmd = ["g++", "-O1", "-std=c++17", "-I" + ROOT, os.path.join(ROOT, "tests", "cpp", "facecheck_tests.cpp"), "-o", str(exe)]
    subprocess.run(cmd + (["-fopenmp"] if omp else []), check=True)
    p = subprocess.run([str(exe)], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-2000:]
    m = re.search(r"(\d+) passed, (\d+) failed", p.stdout)
    assert m and int(m.group(2)) == 0 and int(m.group(1)) >= 26


def test_kutu_facecheck_satiri(tmp_path):
    """Son denetim iç yüzler dahil yüz-yüz topolojisini raporlar; kutu örneğinde hata yok."""
    if not os.path.exists(BACKEND) or not os.path.exists(os.path.join(ROOT, "run", "kutu.cfg")):
        pytest.skip("polyMesher ikilisi ya da run/kutu.cfg yok")
    sat = [l for l in open(os.path.join(ROOT, "run", "kutu.cfg")).read().splitlines() if not l.startswith("output")]
    cfg = tmp_path / "c.cfg"
    cfg.write_text("\n".join(sat + [f"output openfoam {tmp_path}/case"]) + "\n")
    p = subprocess.run([BACKEND, str(cfg)], cwd=os.path.join(ROOT, "run"), capture_output=True, text=True)
    assert "RESULT: mesh valid" in p.stdout
    m = re.search(r"\[FACECHECK\] ic_yuz_dahil alt_kume_yuz=(\d+) ardisik_olmayan=(\d+) ayni_kume=(\d+) sonuc=(\w+)", p.stdout)
    assert m, p.stdout[-3000:]
    assert m.group(1) == "0" and m.group(2) == "0" and m.group(3) == "0" and m.group(4) == "gecti"
