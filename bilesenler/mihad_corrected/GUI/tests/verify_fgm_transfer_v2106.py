"""CLI check for the DEV-020 4,352-cell Can fixture. Never run in the input case."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core import decomposition as D
from foamstudio.core.foamenv import FoamInstallation


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def uniform_fields(folder, *, reference=False):
    result = {}
    for f in sorted(folder.iterdir()):
        if f.is_file():
            match = re.search(r"internalField\s+uniform\s+([^;]+);", f.read_text(encoding="ascii"))
            if not match:
                raise ValueError(f"Expected a uniform initial field in {f.name}")
            result[f.name] = list(map(float, match[1].strip("()").split()))
    if len(result) != 11 or (reference and result.get("C") != [0.2665474841]):
        raise ValueError("Expected the original DEV-020 Can initial state")
    return result


def verify(runtime, source, output):
    inst = FoamInstallation.detect(runtime)
    exe = inst.exe("decomposePar")
    source = source.resolve()
    output = output.resolve()
    if output.is_relative_to(source) or output.is_relative_to(inst.root.resolve()):
        raise ValueError("Use a new test folder outside the input and runtime")
    expected = uniform_fields(source / "0", reference=True)
    output.mkdir(parents=True, exist_ok=False)
    base = inst.environment()
    results = {"exe_sha256": digest(exe), "initial": expected}
    for label, env in [("default", base), ("transfer", D.transfer_environment(base))]:
        case = output / label
        for sub in ("0", "constant", "system"):
            shutil.copytree(source / sub, case / sub, ignore=shutil.ignore_patterns("fgmTable"))
        ctrl = case / "system/controlDict"
        text, count = re.subn(r"(?m)^writePrecision\s+8\s*;", "writePrecision " +
                             D.transfer_write_precision() + ";", ctrl.read_text(encoding="utf8"))
        if count != 1:
            raise ValueError("Expected one eight-digit writePrecision entry")
        ctrl.write_text(text, encoding="utf8", newline="\n")
        before = {p: digest(p) for p in case.rglob("*") if p.is_file()}
        lib = "libcompressibleTurbulenceModels." + ("dll" if inst.windows_binaries else "so")
        with (case / "log.decomposePar").open("xb") as log:
            subprocess.run([exe, "-time", "0", "-lib", lib], env=env, cwd=case,
                           stdout=log, stderr=subprocess.STDOUT, timeout=90, check=True)
        if any(digest(p) != value for p, value in before.items()):
            raise RuntimeError("A working input was modified by the transfer")
        observed = [uniform_fields(case / f"processor{rank}/0") for rank in range(2)]
        if label == "default":
            if not all(v["C"] == [0.26654748] for v in observed):
                raise RuntimeError("Original rounding was not reproduced")
        elif any(v != expected for v in observed):
            raise RuntimeError("Decomposed fields do not match the input")
        results[label] = {"fields": observed, "control_sha256": digest(ctrl)}
    if results["default"]["control_sha256"] != results["transfer"]["control_sha256"]:
        raise RuntimeError("Unexpected dictionary difference")
    (output / "verification.json").write_text(json.dumps(results, indent=2), encoding="utf8")
    print("Default rounding reproduced. Transfer matched 11 fields on both ranks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    verify(args.runtime, args.source, args.output)
