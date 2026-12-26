"""NO kinetiği (fgmEmissions/noxKinetics.H) derlenip bilinen sınır durumlarla karşılaştırılır.

GRI-Mech 3.0 alevleriyle karşılaştırma Cantera ister: fgm/openfoam/tests/emissions/verify.py.
"""
import ctypes
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

FOAM = Path(__file__).resolve().parents[1] / "bilesenler/mihad_corrected/fgm/openfoam"
STATE = ("T M O2 O H OH H2 H2O CO CO2 N2 CH CH2 CH2S CH3 CH4 HCCO").split()
THERMAL, PROMPT, N2O, NNH, REBURN, GRI30 = 1, 2, 4, 8, 16, 32
ARRAY = np.ctypeslib.ndpointer(float, flags="C")


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    compiler = shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        pytest.skip("C++ derleyicisi yok")
    out = tmp_path_factory.mktemp("emisyon") / "kinetik.so"
    subprocess.run([compiler, "-std=c++14", "-Wall", "-Werror", "-O2", "-shared", "-fPIC", "-I",
                    str(FOAM / "src/fgmEmissions"), str(FOAM / "tests/emissions/kinetics.cpp"), "-o", str(out)], check=True)
    lib = ctypes.CDLL(str(out))
    lib.noxRate.argtypes = [ctypes.c_int, ARRAY, ARRAY, ctypes.c_int, ARRAY]
    lib.layerYield.argtypes = [ctypes.c_int] + [ARRAY] * 5
    return lib


def rates(lib, routes, NO=0.0, **state):
    """d[NO]/dt, HCN üretimi, HCN oksidasyonu, havuz verimi [kmol, m3, s]"""
    y = np.array([[state.get(name, 0.0) for name in STATE]])
    y[0, 1] = sum(v for k, v in state.items() if k != "T")
    out = np.zeros(4)
    lib.noxRate(1, y, np.array([NO]), routes, out)
    return out


HOT = dict(T=2200.0, O2=1e-4, O=2e-6, H=1e-6, OH=1e-5, N2=4e-3, H2O=1e-3)


def test_isil_no_iki_zeldovich_adimindan_gelir(lib):
    """NO yokken her N2 ayrılması 2 NO verir: 2 k1 [O][N2]"""
    expected = 2 * 1.8e11 * math.exp(-38370 / HOT["T"]) * HOT["O"] * HOT["N2"]
    assert rates(lib, THERMAL, **HOT)[0] == pytest.approx(expected, rel=1e-6)


def test_no_dengede_durur(lib):
    """Net hız NO arttıkça düşer ve N2 + O2 = 2 NO dengesinin yakınında sıfırlanır (O, O2 ile dengede)"""
    R, T = 8.314, 2200.0
    Kp_NO = math.exp(-(90290 - 12.4 * T) / (R * T))             # 0,5 N2 + 0,5 O2 = NO
    Kc_O = math.exp(-(249170 * 2 - 2 * 65.0 * T) / (R * T) + 0.0) * 101325 / (R * 1000 * T)
    s = dict(HOT, O=math.sqrt(Kc_O * HOT["O2"]), OH=0.0, H=0.0)
    equilibrium = Kp_NO * math.sqrt(HOT["N2"] * HOT["O2"])
    low, high = 0.0, 100 * equilibrium
    for _ in range(60):
        mid = 0.5 * (low + high)
        low, high = (mid, high) if rates(lib, THERMAL, NO=mid, **s)[0] > 0 else (low, mid)
    assert low == pytest.approx(equilibrium, rel=0.25)


def test_yollar_ayri_acilir(lib):
    s = dict(HOT, CH=1e-8, CH2=1e-7, CH3=1e-6)
    assert rates(lib, 0, **s)[:2].tolist() == [0, 0]
    assert rates(lib, PROMPT, **s)[1] > 0 and rates(lib, THERMAL, **s)[1] == 0
    assert 1.5 < rates(lib, PROMPT | GRI30, **s)[1] / rates(lib, PROMPT, **s)[1] < 2.5
    assert rates(lib, N2O, **s)[0] > 0 and rates(lib, NNH, **s)[0] > 0
    burnt = rates(lib, REBURN, NO=1e-6, **s)
    assert burnt[1] > 0
    assert rates(lib, 63, **dict(s, T=500.0))[:2].tolist() == [0, 0]


def test_ch_yoksa_ch2_den_hesaplanir(lib):
    s = dict(HOT, CH2=1e-7, CH=-1.0)
    assert rates(lib, PROMPT, **s)[1] > 0
    assert rates(lib, PROMPT, **dict(s, CH2=0.0))[1] == 0


def test_alev_tabakasi_verimi(lib):
    """Kaynak omega ile orantılıysa verim o orandır; dar bir tepe ortalamadan az sayılmaz"""
    n = 121
    C = np.linspace(0, 0.2, n)
    c = C / C[-1]
    omega, D = 500 * c**4 * (1 - c), np.full(n, 6e-5)
    out = np.zeros(1)
    lib.layerYield(n, C, omega, D, 0.03 * omega, out)
    assert out[0] == pytest.approx(0.03, rel=0.04)
    lib.layerYield(n, C, 7 * omega, D, 0.21 * omega, out)      # hız ölçeği verimi değiştirmez
    assert out[0] == pytest.approx(0.03, rel=0.04)
    lib.layerYield(n, C, 0 * omega, D, omega, out)
    assert out[0] == 0
