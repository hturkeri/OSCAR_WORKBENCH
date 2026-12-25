"""EWT cebir çekirdeklerini yerel g++ ile derleyip koşturur (OpenFOAM gerekmez).

    python3 tests/ewtKernels/verify.py
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / "src/fgmEnhancedWallTreatment"


def main():
    cxx = os.environ.get("CXX") or shutil.which("g++") or shutil.which("clang++")
    if not cxx:
        print("C++ derleyicisi yok")
        return 2
    failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for source in sorted(HERE.glob("*.cpp")):
            exe = Path(tmp) / source.stem
            subprocess.run([cxx, "-std=c++14", "-O2", "-I", str(SRC), str(source), "-o", str(exe)],
                           check=True)
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            print(source.name, "GEÇTİ" if run.returncode == 0 else "KALDI")
            print("   " + (run.stdout + run.stderr).strip().replace("\n", "\n   "))
            failed += run.returncode != 0
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
