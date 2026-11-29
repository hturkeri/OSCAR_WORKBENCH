"""Tet listesi yardımcıları (pm_tetextract.hpp): TetFaceCount ve tetCompact C++ birim testleri (paralel = seri, her iş parçacığı sayısı)."""
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_cpp_tet_cikarma_birim_testleri(tmp_path):
    exe = tmp_path / "tetextract_tests"
    subprocess.run(["g++", "-O1", "-std=c++17", "-fopenmp", "-I" + ROOT, os.path.join(ROOT, "tests", "cpp", "tetextract_tests.cpp"), "-o", str(exe)], check=True)
    p = subprocess.run([str(exe)], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-2000:]
    m = re.search(r"(\d+) passed, (\d+) failed", p.stdout)
    assert m and int(m.group(2)) == 0 and int(m.group(1)) >= 40
