"""noxKinetics.H against GRI-Mech 3.0 in laminar flames (needs Cantera and g++).

The flames are solved by Cantera with the full mechanism. The transport equations of NO and HCN are
then solved again on the same flame with the reduced rates and compared with the NO of Cantera.
"""
import ctypes
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cantera as ct
import numpy as np

HERE = Path(__file__).resolve().parent
SPECIES = ['O2', 'O', 'H', 'OH', 'H2', 'H2O', 'CO', 'CO2', 'N2', 'CH', 'CH2', 'CH2(S)', 'CH3', 'CH4', 'HCCO']
ALL, GRI30 = 31, 32
W_NO, W_HCN = 30.006, 27.026
#: kind, pressure [atm], equivalence ratio or mass flux [kg/m2/s], air temperature [K]
CASES = [('premixed', 1, .7, 300), ('premixed', 1, 1.0, 300), ('premixed', 1, 1.3, 300), ('premixed', 4, .6, 470),
         ('premixed', 10, .5, 650), ('diffusion', 1, .15, 291), ('diffusion', 1, .4, 291), ('diffusion', 4, .5, 470)]
LIMIT = 0.25            # largest accepted difference of the NO peak


def load(folder):
    path = Path(folder) / 'kinetics.so'
    if not path.exists():
        subprocess.run(['g++', '-O2', '-shared', '-fPIC', '-I', str(HERE.parents[1] / 'src/fgmEmissions'),
                        str(HERE / 'kinetics.cpp'), '-o', str(path)], check=True)
    f = ctypes.CDLL(str(path)).noxRate
    a = np.ctypeslib.ndpointer(float, flags='C')
    f.argtypes = [ctypes.c_int, a, a, ctypes.c_int, a]
    return f


def flame(kind, pressure, x, T_air):
    gas = ct.Solution('gri30.yaml')
    gas.TP = T_air, pressure*ct.one_atm
    if kind == 'premixed':
        gas.set_equivalence_ratio(x, 'CH4', 'O2:.21,N2:.79')
        f = ct.FreeFlame(gas, width=.03/pressure**.5)
    else:                                   # fuel jet of the Sandia piloted flames
        f = ct.CounterflowDiffusionFlame(gas, width=.02)
        f.fuel_inlet.X, f.fuel_inlet.T = 'CH4:.25,O2:.1575,N2:.5925', 294
        f.oxidizer_inlet.X, f.oxidizer_inlet.T = 'O2:.21,N2:.79', T_air
        f.fuel_inlet.mdot = f.oxidizer_inlet.mdot = x
    f.set_refine_criteria(ratio=3, slope=.08, curve=.12)
    f.solve(0, auto=True)
    return f


def solve(rate, f, routes):
    """Mass fraction of NO from the reduced rates on the solved flame."""
    x, names, rho, conc = f.grid, f.gas.species_names, f.density, f.concentrations
    y = np.zeros((len(x), 17))
    y[:, 0], y[:, 1] = f.T, conc.sum(0)
    for i, s in enumerate(SPECIES):
        y[:, 2 + i] = conc[names.index(s)]
    free = isinstance(f, ct.FreeFlame)
    flux, n = rho*f.velocity, len(x)

    def operator(species):
        D, A = f.mix_diff_coeffs_mass[names.index(species)]*rho, np.zeros((n, n))
        A[0, 0] = A[-1, -1] = 1
        if free:
            A[-1, -2] = -1
        for j in range(1, n - 1):
            left, right = x[j] - x[j - 1], x[j + 1] - x[j]
            h = (left + right)/2
            a, b = (D[j] + D[j - 1])/2/left/h, (D[j] + D[j + 1])/2/right/h
            A[j, j - 1:j + 2] += [-a, a + b, -b]
            if flux[j] > 0:
                A[j, j - 1:j + 1] += [-flux[j]/left, flux[j]/left]
            else:
                A[j, j:j + 2] += [-flux[j]/right, flux[j]/right]
        return A

    def rates(Y):
        out = np.zeros((n, 4))
        rate(n, y, np.maximum(rho*Y/W_NO, 0), routes, out)
        return out

    A_NO, A_HCN, inner = operator('NO'), operator('HCN'), np.r_[0, np.ones(n - 2), 0]
    Y = np.zeros(n)
    for _ in range(200):
        r = rates(Y)
        hcn = np.maximum(np.linalg.solve(A_HCN + np.diag(r[:, 2]*rho*inner), r[:, 1]*W_HCN*inner), 0)

        def source(q):
            return (q[:, 0] + q[:, 3]*q[:, 2]*rho*hcn/W_HCN)*W_NO
        step = 1e-7
        slope = np.minimum((source(rates(Y + step)) - source(r))/step, 0)*inner
        new = np.maximum(np.linalg.solve(A_NO - np.diag(slope), source(r)*inner - slope*Y), 0)
        change, Y = abs(new - Y).max(), new
        if change < 1e-10:
            break
    return Y


def run(args):
    case, folder = args
    rate, f = load(folder), flame(*case)
    full = f.Y[f.gas.species_names.index('NO')].max()*1e6
    return case, f.T.max(), full, solve(rate, f, ALL | GRI30).max()*1e6, solve(rate, f, ALL).max()*1e6, \
        solve(rate, f, 1).max()*1e6


def main():
    ct.suppress_thermo_warnings()
    failed = []
    with tempfile.TemporaryDirectory() as folder:
        load(folder)
        print(f'{"NO peak, mass ppm":38s}{"Tmax K":>7s}{"GRI 3.0":>9s}{"reduced":>9s}{"prompt 2.11":>12s}{"thermal":>9s}')
        with ProcessPoolExecutor() as pool:
            for case, T, full, reduced, slow, thermal in pool.map(run, [(c, folder) for c in CASES]):
                print(f'{str(case):38s}{T:7.0f}{full:9.1f}{reduced:9.1f}{slow:12.1f}{thermal:9.1f}', flush=True)
                if abs(reduced/full - 1) > LIMIT:
                    failed.append(case)
    if failed:
        sys.exit(f'difference above {LIMIT:.0%}: {failed}')
    print('OK')


if __name__ == '__main__':
    main()
