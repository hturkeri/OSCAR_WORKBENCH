"""Yüzey boyut alanı (pm_surf.hpp): C++ birim testleri ve backend duman testleri (kutu + periyodik sektör)."""
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND = os.path.join(ROOT, "polyMesher")
ACIK = ["faceSizing local", "gapCells 4", "narrowFaceCells 1", "featureEdges wall", "surfaceImprove on"]


def test_cpp_birim_testleri(tmp_path):
    exe = tmp_path / "surf_tests"
    subprocess.run(["g++", "-O1", "-std=c++17", "-I" + ROOT, os.path.join(ROOT, "tests", "cpp", "surf_tests.cpp"), "-o", str(exe)], check=True)
    p = subprocess.run([str(exe)], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-2000:]
    m = re.search(r"(\d+) passed, (\d+) failed", p.stdout)
    assert m and int(m.group(2)) == 0 and int(m.group(1)) >= 100


def _kos(tmp_path, taban, ek, ad):
    if not os.path.exists(BACKEND):
        pytest.skip("polyMesher ikilisi yok")
    if not os.path.isfile(os.path.join(ROOT, "run", taban)):
        pytest.skip(f"run/{taban} yok (geliştirme klasöründe de yok)")
    d = tmp_path / ad
    d.mkdir()
    sat = [l for l in open(os.path.join(ROOT, "run", taban)).read().splitlines() if not l.startswith("output")]
    cfg = d / "c.cfg"
    cfg.write_text("\n".join(sat + ek + [f"output openfoam {d}/case"]) + "\n")
    p = subprocess.run([BACKEND, str(cfg)], cwd=os.path.join(ROOT, "run"), capture_output=True, text=True)
    return p.stdout, d


def _oku(d):
    return b"".join(open(os.path.join(d, "case", "constant", "polyMesh", f), "rb").read() for f in ("points", "faces", "owner", "neighbour"))


def test_kutu_ozellikler_acik_gecerli_ve_tekrarlanabilir(tmp_path):
    o1, d1 = _kos(tmp_path, "kutu.cfg", ACIK, "a")
    o2, d2 = _kos(tmp_path, "kutu.cfg", ACIK, "b")
    assert "RESULT: mesh valid" in o1
    for etiket in ("[SURF] egrilik", "[SURF] yakinlik", "[SURF] dar_yuz", "[SURF] yuz_ici_buyume", "[SURF] alan", "[SURF] iyilestirme",
                   "[SURF] ozellik_kenari"):
        assert etiket in o1, etiket
    assert _oku(d1) == _oku(d2)
    shutil.rmtree(d1), shutil.rmtree(d2)


def test_kapali_anahtarlar_varsayilanla_ayni(tmp_path):
    """Açıkça kapalı yazılan anahtarlar = hiç yazılmamış (varsayılan): aynı bayt."""
    o1, d1 = _kos(tmp_path, "kutu.cfg", [], "a")
    o2, d2 = _kos(tmp_path, "kutu.cfg", ["faceSizing auto", "surfaceCurvature off", "gapCells 0", "narrowFaceCells 0", "featureEdges cap",
                                         "surfaceImprove off"], "b")
    assert "[SURF]" not in o1 and "[SURF]" not in o2
    assert _oku(d1) == _oku(d2)


def test_periyodik_sektor_ozellikler_acik(tmp_path):
    o, d = _kos(tmp_path, "sec.cfg", ACIK, "s")
    assert "RESULT: mesh valid" in o
    assert re.search(r"\[SURF\] periyodik dugum_cifti=(\d+)", o) and int(re.search(r"\[SURF\] periyodik dugum_cifti=(\d+)", o).group(1)) > 0


def test_gecersiz_anahtar_degerleri(tmp_path):
    for ek in (["faceSizing yerel"], ["surfaceGrowth 0.9"], ["gapCells -1"], ["gapAngle 120"], ["featureEdges cad"], ["gapCells 3 yamalar a"]):
        o, d = _kos(tmp_path, "kutu.cfg", ek, "x" + str(abs(hash(ek[0])) % 10**6))
        assert "RESULT: mesh valid" not in o
