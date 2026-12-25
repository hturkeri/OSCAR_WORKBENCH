"""WSGG gaz ışınım verisi (fgmRadiation/wsggWeights.H) derlenip Leckner (1972) yayma katsayısıyla karşılaştırılır."""
import math
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "bilesenler/mihad_corrected/fgm/openfoam/src/fgmRadiation"
PROGRAM = """
#include "wsggWeights.H"
#include <cstdio>
int main()
{
    double ratio, T;
    while (std::scanf("%lf %lf", &ratio, &T) == 2)
    {
        const wsgg::State s = wsgg::evaluate(ratio, T);
        for (int i = 0; i < wsgg::nGases; ++i) std::printf("%.12g %.12g ", s.weight[i], s.kappaPressure[i]);
        std::printf("\\n");
    }
}
"""


@pytest.fixture(scope="module")
def evaluate(tmp_path_factory):
    compiler = shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        pytest.skip("C++ derleyicisi yok")
    d = tmp_path_factory.mktemp("wsgg")
    (d / "main.cpp").write_text(PROGRAM, encoding="utf-8")
    exe = d / "wsgg"
    subprocess.run([compiler, "-std=gnu++11", "-Wall", "-Werror", "-I", str(SRC), str(d / "main.cpp"), "-o", str(exe)],
                   check=True)

    def run(ratio, temperature):
        out = subprocess.run([str(exe)], input=f"{ratio} {temperature}\n", capture_output=True, text=True, check=True)
        v = [float(x) for x in out.stdout.split()]
        return v[::2], v[1::2]
    return run


# oran pH2O/pCO2, toplam basınç [atm], kalınlık [m], T [K], Leckner yayma katsayısı; pCO2 + pH2O = 0,2 x basınç
@pytest.mark.parametrize("ratio, pressure, length, temperature, leckner", [
    (1, 1, 0.1, 1500, 0.059),
    (1, 1, 1, 1000, 0.249),
    (2, 1, 0.1, 1500, 0.057),
    (2, 1, 1, 2000, 0.138),
    (1, 3.65, 0.1, 2000, 0.081),
])
def test_yayma_katsayisi_leckner_ile_uyumlu(evaluate, ratio, pressure, length, temperature, leckner):
    weight, kappa = evaluate(ratio, temperature)
    emissivity = sum(w * (1 - math.exp(-k * 0.2 * pressure * length)) for w, k in zip(weight, kappa))
    assert emissivity == pytest.approx(leckner, rel=0.15)


@pytest.mark.parametrize("ratio", [0, 1, 1.5, 2, 1e9])
@pytest.mark.parametrize("temperature", [1, 300, 600, 1500, 2400, 5000])
def test_agirliklar_gecerli(evaluate, ratio, temperature):
    weight, kappa = evaluate(ratio, temperature)
    assert sum(weight) == pytest.approx(1)
    assert all(0 <= w <= 1 for w in weight)
    assert kappa[0] == 0 and kappa[1] < kappa[2] < kappa[3]


def test_tablo_disi_sinirlanir(evaluate):
    assert evaluate(0.5, 5000) == evaluate(1, 2400)
    assert evaluate(4, 100) == evaluate(2, 300)
