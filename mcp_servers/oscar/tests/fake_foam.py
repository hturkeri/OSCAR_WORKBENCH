#!/usr/bin/env python3
"""Sahte OpenFOAM uygulaması (testler için). Davranış argv[0] adına ve <vaka>/fake_mode dosyasına göre:
ok (varsayılan) | diverge (ıraksar, FPE yığınıyla çöker) | fgmfatal (FGM basınç toleransı FatalError) | slow."""
import math
import os
import re
import shutil
import sys
import time
from pathlib import Path

app = Path(sys.argv[0]).name
args = sys.argv[1:]
case = Path(args[args.index("-case") + 1]) if "-case" in args else Path.cwd()
mode = (case / "fake_mode").read_text().strip() if (case / "fake_mode").is_file() else "ok"
print("/*---------------------------------------------------------------------------*\\")
print("Build  : _fake-OpenFOAM-v2106")
print(f"Exec   : {app} " + " ".join(args))
print("nProcs : 1")
print("")
if app == "checkMesh":
    print("Checking geometry...")
    print("    Mesh non-orthogonality Max: 12.5 average: 3.1")
    print("    Max skewness = 0.4 OK.")
    print("")
    print("Mesh OK.")
    print("End")
    sys.exit(0)
if not app.endswith("Foam") and not app.endswith("FOAM"):
    print(f"{app}: done")
    print("End")
    sys.exit(0)
cd = (case / "system" / "controlDict").read_text()
end = float(re.search(r"endTime\s+([\d.eE+-]+);", cd).group(1))
times = sorted((float(p.name) for p in case.iterdir() if p.is_dir() and re.fullmatch(r"[\d.eE+-]+", p.name)))
start = times[-1] if times else 0.0
debug = os.environ.get("OSCAR_DEBUG")
print("Starting time loop\n")
n = int(round(end - start))
for k in range(1, n + 1):
    t = start + k
    if (case / "foamstudio.stop").exists():
        print(f"Time = {t:g}\n\nabort: writeNow\n")
        break
    if mode == "diverge" and k > 8:
        r = 1e-3 * 10 ** (k - 8)
    else:
        r = 0.1 * 0.8 ** k
    print(f"Time = {t:g}\n")
    print(f"smoothSolver:  Solving for Ux, Initial residual = {r:.6g}, Final residual = {r / 10:.3g}, No Iterations 2")
    print(f"smoothSolver:  Solving for Uy, Initial residual = {r:.6g}, Final residual = {r / 10:.3g}, No Iterations 2")
    print(f"GAMG:  Solving for p, Initial residual = {2 * r:.6g}, Final residual = {r / 50:.3g}, No Iterations 5")
    print(f"time step continuity errors : sum local = {r * 1e-3:.3g}, global = 1e-12, cumulative = 1e-12")
    if debug:
        print("fieldMinMax oscarDebugMinMax execute:")
        tmax = 300 + (1e5 * r if mode == "diverge" else 10)
        print(f"    min(p) = {-r:.6g} in cell 0 at location (0.5 0.5 0.5)")
        print(f"    max(p) = {r:.6g} in cell 2 at location (2.5 0.5 0.5)")
        print(f"    max(mag(U)) = {5 + r * 1e4 if mode == 'diverge' else 5.1:.6g} in cell 1 at location (1.5 0.5 0.5)")
        print("")
    print(f"ExecutionTime = {k * 0.01:.2f} s  ClockTime = {k * 0.01:.2f} s\n")
    sys.stdout.flush()
    if mode == "slow":
        time.sleep(0.2)
    else:
        time.sleep(0.005)
    if mode == "diverge" and k == 14:
        print("#0  Foam::error::printStack(Foam::Ostream&) at ??:?")
        print("#1  Foam::sigFpe::sigHandler(int) at ??:?")
        print("#2  Foam::GAMGSolver::solve() at ??:?")
        print("Floating point exception (core dumped)")
        sys.stdout.flush()
        sys.exit(136)
    if mode == "fgmfatal" and k == 6:
        print("\n--> FOAM FATAL ERROR: (openfoam-2106)\nPressure outside single-pressure table tolerance: 0.09\n")
        print("    From void Foam::FGMThermo::checkPressure() const\n    in file FGMThermo.C at line 210.\n\nFOAM exiting\n")
        sys.exit(1)
last = case / f"{start + k:g}"
if (case / "0").is_dir() and not last.exists():
    shutil.copytree(case / "0", last)
print("End")
