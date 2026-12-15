"""Çıkış sıcaklık profili (OTDF / RTDF): sentetik ASCII OpenFOAM vakası, sonuç analitik olarak bilinir."""
import math

import numpy as np
import pytest

from workbench.engines import exit_profile as ep

HDR = "FoamFile\n{{\n    version 2.0;\n    format ascii;\n    class {cls};\n    object {obj};\n}}\n"
NR, NT = 20, 12                           # radyal x çevresel yüz sayısı (her yamada)
R0, R1, SECTOR = 31.0, 50.0, math.radians(45.0)


def _ring_patch(x):
    """x düzleminde r=R0..R1, θ=±22.5° halka sektörü: dörtgen yüzler, (iy, it) sırasıyla."""
    pts, faces, rings = [], [], []
    rs = np.linspace(R0, R1, NR + 1)
    ts = np.linspace(-SECTOR / 2, SECTOR / 2, NT + 1)
    idx = {}
    for i, r in enumerate(rs):
        for j, t in enumerate(ts):
            idx[i, j] = len(pts)
            pts.append((x, r * math.cos(t), r * math.sin(t)))
    for i in range(NR):
        for j in range(NT):
            faces.append([idx[i, j], idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1]])
            rings.append(i)
    return pts, faces, rings


def _write_case(tmp_path, T_out, phi_out, T_in=440.0, zero_gradient=False, binary=False):
    case = tmp_path / "vaka"
    mesh = case / "constant" / "polyMesh"
    mesh.mkdir(parents=True)
    p_in, f_in, _ = _ring_patch(0.0)
    p_out, f_out, _ = _ring_patch(110.0)
    off = len(p_in)
    pts = p_in + p_out
    faces = f_in + [[v + off for v in f] for f in f_out]
    n = len(f_in)
    (mesh / "points").write_text(HDR.format(cls="vectorField", obj="points").replace("ascii", "binary" if binary else "ascii")
                                 + f"{len(pts)}\n(\n" + "\n".join(f"({a} {b} {c})" for a, b, c in pts) + "\n)\n")
    (mesh / "faces").write_text(HDR.format(cls="faceList", obj="faces") + f"{len(faces)}\n(\n"
                                + "\n".join(f"4({' '.join(map(str, f))})" for f in faces) + "\n)\n")
    (mesh / "owner").write_text(HDR.format(cls="labelList", obj="owner") + f"{len(faces)}\n(\n"
                                + "\n".join(str(i) for i in range(len(faces))) + "\n)\n")
    (mesh / "boundary").write_text(HDR.format(cls="polyBoundaryMesh", obj="boundary") +
                                   f"2\n(\n    inlet\n    {{\n        type patch;\n        nFaces {n};\n        startFace 0;\n    }}\n"
                                   f"    outlet\n    {{\n        type patch;\n        nFaces {n};\n        startFace {n};\n    }}\n)\n")
    t = case / "250"
    t.mkdir()
    lst = lambda v: f"nonuniform List<scalar> {len(v)}\n(\n" + "\n".join(f"{x:.10g}" for x in v) + "\n)"
    if zero_gradient:
        internal = lst(list(np.full(n, T_in)) + list(T_out))
        out_blk = "type zeroGradient;"
    else:
        internal = "uniform 300"
        out_blk = f"type inletOutlet;\n        inletValue uniform 300;\n        value {lst(T_out)};"
    (t / "T").write_text(HDR.format(cls="volScalarField", obj="T") + f"dimensions [0 0 0 1 0 0 0];\n"
                         f"internalField {internal};\nboundaryField\n{{\n    inlet\n    {{\n        type fixedValue;\n"
                         f"        value uniform {T_in};\n    }}\n    outlet\n    {{\n        {out_blk}\n    }}\n}}\n")
    (t / "phi").write_text(HDR.format(cls="surfaceScalarField", obj="phi") + "dimensions [1 0 -1 0 0 0 0];\n"
                           f"internalField nonuniform List<scalar> 0();\nboundaryField\n{{\n    inlet\n    {{\n"
                           f"        type calculated;\n        value uniform -0.001;\n    }}\n    outlet\n    {{\n"
                           f"        type calculated;\n        value {lst(phi_out)};\n    }}\n}}\n")
    return case


def _rings():
    return np.array(_ring_patch(110.0)[2])


def _profile(rel):
    return 1050.0 + 150.0 * np.sin(math.pi * rel) * (1.0 - 0.6 * rel)       # tepe ~%40 yükseklikte


def test_radial_only_profile_otdf_equals_rtdf(tmp_path):
    rings = _rings()
    rel = (rings + 0.5) / NR
    T = _profile(rel)
    phi = np.ones_like(T)                                   # debi: yüz başına eşit (beklenen değer basit)
    case = _write_case(tmp_path, T, phi)
    r = ep.compute(case, {"targets": {"OTDF_max": 0.25, "RTDF_min": 0.12, "RTDF_max": 0.16}}, out_dir=tmp_path / "o")
    T4 = T.mean()
    assert r["T3_cfd"] == pytest.approx(440.0) and r["T4_exit"] == pytest.approx(T4, abs=2e-6)
    exp = (T.max() - T4) / (T4 - 440.0)
    assert r["OTDF"] == pytest.approx(exp, abs=2e-6)
    assert r["RTDF"] == pytest.approx(exp, abs=2e-6)        # T yalnız r'ye bağlı: halka ortalaması = yüz değeri
    peak = (np.argmax(_profile((np.arange(NR) + 0.5) / NR)) + 0.5) / NR
    assert r["r_peak"] == pytest.approx(peak, abs=1e-6)
    m = min((0.25 - r["OTDF"]) / 0.02, (r["RTDF"] - 0.12) / 0.01, (0.16 - r["RTDF"]) / 0.01)
    assert r["MARGIN"] == pytest.approx(m, abs=1e-3)           # m yuvarlanmış OTDF/RTDF ile
    rows = (tmp_path / "o" / "exit_profile.csv").read_text(encoding="utf-8").splitlines()
    assert len(rows) == NR + 1


def test_hot_spot_raises_otdf_not_rtdf_much(tmp_path):
    rings = _rings()
    T = np.full(len(rings), 1050.0)
    T[5 * NT + 3] += 400.0                                  # tek sıcak yüz
    case = _write_case(tmp_path, T, np.ones_like(T))
    r = ep.compute(case, {})
    T4 = T.mean()
    assert r["OTDF"] == pytest.approx((T.max() - T4) / (T4 - 440.0), abs=2e-6)
    assert r["RTDF"] == pytest.approx((1050.0 + 400.0 / NT - T4) / (T4 - 440.0), abs=2e-6)
    assert r["OTDF"] > 5 * r["RTDF"]


def test_zero_gradient_outlet_uses_owner_cells_and_mass_weighting(tmp_path):
    rings = _rings()
    T = _profile((rings + 0.5) / NR)
    phi = 1.0 + rings.astype(float)                         # dış halkalara daha çok debi
    case = _write_case(tmp_path, T, phi, zero_gradient=True)
    r = ep.compute(case, {})
    T4 = float((T * phi).sum() / phi.sum())
    assert r["T4_exit"] == pytest.approx(T4, abs=2e-6)
    assert r["OTDF"] == pytest.approx((T.max() - T4) / (T4 - 440.0), abs=2e-6)


def test_explicit_T3_and_errors(tmp_path):
    rings = _rings()
    T = np.full(len(rings), 1050.0)
    case = _write_case(tmp_path, T, np.ones_like(T))
    assert ep.compute(case, {"T3": 500.0})["T3_cfd"] == 500.0
    with pytest.raises(ep.ExitProfileError, match="yaması yok"):
        ep.compute(case, {"patch": "cikis"})
    case2 = _write_case(tmp_path / "b", T, np.ones_like(T), binary=True)
    with pytest.raises(ep.ExitProfileError, match="binary"):
        ep.compute(case2, {})
    cold = _write_case(tmp_path / "c", np.full(len(rings), 440.0), np.ones(len(rings)))
    with pytest.raises(ep.ExitProfileError, match="sıcaklık artışı yok"):
        ep.compute(cold, {})
