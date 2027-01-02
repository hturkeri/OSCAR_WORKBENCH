"""Linux OpenFOAM (apt/ESI, etc/bashrc) komut üretimi; gerçek OpenFOAM gerekmez."""
import os
import stat
from pathlib import Path

import pytest

from workbench.engines import oscar_common as oc
from workbench.engines.foam_fallback import read_patch_scalar, write_surface_reports

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Linux'a özgü")


def fake_foam(tmp_path, version="v2106"):
    root = tmp_path / "of"
    (root / "etc").mkdir(parents=True)
    (root / "etc" / "bashrc").write_text(f"export WM_PROJECT_VERSION={version}\nexport WM_PROJECT_DIR={root}\n"
                                         f"export FOAM_APPBIN={root}/bin\nexport PATH={root}/bin:$PATH\n"
                                         "export PWD=/nonexistent\n")
    b = root / "bin"
    b.mkdir()
    for n in ("simpleFoam", "decomposePar", "mpirun"):
        p = b / n
        p.write_text("#!/bin/sh\necho ok\n")
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return root


def test_linux_installation_from_bashrc(tmp_path, monkeypatch):
    root = fake_foam(tmp_path)
    monkeypatch.setenv("MTAGWB_FOAM_ROOT", str(root))
    monkeypatch.delenv("FOAMSTUDIO_FOAM_ROOT", raising=False)
    inst = oc._linux_installation({})
    assert isinstance(inst, oc.LinuxFoamInstallation)
    assert inst.version == "v2106" and inst.api == "2106" and not inst.windows_binaries
    assert inst.has_app("simpleFoam") and not inst.has_app("yokFoam") and inst.parallel_available
    env = inst.environment()
    assert env["WM_PROJECT_DIR"] == str(root) and "PWD" not in env and str(root / "bin") in env["PATH"]
    prog, args = inst.command("simpleFoam", ["-case", "/c"])
    assert prog == str(root / "bin" / "simpleFoam") and args == ["-case", "/c"]
    cmd = inst.mpi_command(4, "simpleFoam", ["-parallel", "-case", "/c"])
    assert cmd[0].endswith("mpirun") and "--oversubscribe" in cmd and cmd[cmd.index("-np") + 1] == "4"
    assert cmd[-3:] == ["-parallel", "-case", "/c"] and cmd[-4].endswith("simpleFoam")
    assert oc.app_cmd(inst, "decomposePar", ["-force"])[-1] == "-force"
    assert inst.solver_flags == []


def test_linux_no_openfoam(tmp_path, monkeypatch):
    monkeypatch.delenv("MTAGWB_FOAM_ROOT", raising=False)
    monkeypatch.delenv("FOAMSTUDIO_FOAM_ROOT", raising=False)
    monkeypatch.setattr(oc.shutil, "which", lambda *a, **k: None)
    assert oc._linux_installation({"foam_root": str(tmp_path / "yok")}) is None


def test_linux_path_fallback(tmp_path, monkeypatch):
    root = fake_foam(tmp_path)
    monkeypatch.delenv("MTAGWB_FOAM_ROOT", raising=False)
    monkeypatch.delenv("FOAMSTUDIO_FOAM_ROOT", raising=False)
    monkeypatch.setenv("WM_PROJECT_DIR", str(root))
    monkeypatch.setattr(oc.shutil, "which", lambda n, path=None: str(root / "bin" / n) if n == "simpleFoam" else None)
    inst = oc._linux_installation({})
    assert isinstance(inst, oc.LinuxFoamInstallation) and inst.root == root


def test_decomposition_and_flags(tmp_path, monkeypatch):
    inst = oc.LinuxFoamInstallation(fake_foam(tmp_path, "v1912"))
    monkeypatch.setattr(inst, "graph_decomposition_available", lambda: False)
    assert inst.decomposition_method("scotch") == "hierarchical" and inst.decomposition_method("simple") == "simple"
    monkeypatch.setattr(inst, "graph_decomposition_available", lambda: True)
    assert inst.decomposition_method("scotch") == "scotch"
    monkeypatch.setenv("MTAGWB_FOAM_NOFUNCS", "1")
    assert inst.solver_flags == ["-noFunctionObjects"]


def test_fallback_patch_scalar(tmp_path):
    f = tmp_path / "p"
    f.write_text("FoamFile{}\ninternalField uniform 0;\nboundaryField\n{\n    inlet\n    {\n        type fixedValue;\n"
                 "        value nonuniform List<scalar> 2(1 3);\n    }\n    outlet\n    {\n        value uniform 5;\n    }\n}\n")
    assert read_patch_scalar(f, "inlet", 2) == [1.0, 3.0]
    assert read_patch_scalar(f, "outlet", 3) == [5.0] * 3
    assert read_patch_scalar(f, "inlet", 3) is None and read_patch_scalar(f, "yok", 2) is None


def test_fallback_binary_fields(tmp_path):
    import struct
    from workbench.engines.foam_fallback import read_internal_scalar
    dbl = lambda *v: struct.pack(f"<{len(v)}d", *v)  # noqa: E731
    f = tmp_path / "p"
    f.write_bytes(b'FoamFile\n{\n version 2.0;\n format binary;\n arch "LSB;label=32;scalar=64";\n'
                  b" class volScalarField;\n object p;\n}\ndimensions [0 2 -2 0 0 0 0];\n"
                  b"internalField nonuniform List<scalar> 3(" + dbl(1.5, 2.5, 3.5) + b");\nboundaryField\n{\n inlet\n {\n"
                  b"  type fixedValue;\n  value nonuniform List<scalar> 2(" + dbl(1, 3) + b");\n }\n"
                  b" outlet\n {\n  value uniform 5;\n }\n wall\n {\n  type zeroGradient;\n }\n}\n")
    assert read_internal_scalar(f) == ("list", [1.5, 2.5, 3.5])
    assert read_patch_scalar(f, "inlet", 2) == [1.0, 3.0] and read_patch_scalar(f, "inlet", 3) is None
    assert read_patch_scalar(f, "outlet", 3) == [5.0] * 3
    assert read_patch_scalar(f, "wall", 2) is None and read_patch_scalar(f, "yok", 2) is None


def test_fallback_reports(tmp_path, monkeypatch):
    import json
    import numpy as np
    from workbench.engines import foam_fallback as ff
    case = tmp_path / "case"
    (case / "7").mkdir(parents=True)
    (case / "7" / "p").write_text("boundaryField\n{\n inlet\n {\n value nonuniform List<scalar> 2(10 30);\n }\n}\n")
    (case / "7" / "phi").write_text("boundaryField\n{\n inlet\n {\n value nonuniform List<scalar> 2(-1 -2);\n }\n}\n")
    (case / "foamstudio.json").write_text(json.dumps({"reports": [
        {"name": "p_inlet", "kind": "surface", "operation": "area-weighted-average", "quantity": "p", "surfaces": ["inlet"]},
        {"name": "mdot_inlet", "kind": "surface", "operation": "mass-flow-rate", "quantity": "p", "surfaces": ["inlet"]}]}))
    monkeypatch.setattr(ff, "_patch_areas_vec", lambda c, m, n: {"inlet": (np.array([1.0, 3.0]), np.array([0, 1]))})
    got = write_surface_reports(case, "x")
    assert got == ["p_inlet", "mdot_inlet"]
    from workbench.engines.results_oscar import read_fo_value
    (case / "7" / "p").write_text("internalField nonuniform List<scalar> 2(10 30);\nboundaryField\n{\n inlet\n {\n"
                                  " type zeroGradient;\n }\n}\n")
    write_surface_reports(case, "x")          # 'value' yok (zeroGradient) -> sahip hücre değeri
    assert read_fo_value(case, "p_inlet", kind_files=("surfaceFieldValue.dat",)) == [pytest.approx(25.0)]
    assert read_fo_value(case, "mdot_inlet", kind_files=("surfaceFieldValue.dat",)) == [pytest.approx(-3.0)]


def test_bundled_windows_runtime_skipped_on_linux(tmp_path, monkeypatch):
    """Depodaki gömülü Windows OpenFOAM çalışma zamanı (bilesenler/oscar/openfoam) Linux'ta seçilmez."""
    import os as _os
    from types import SimpleNamespace
    from workbench.engines import oscar_common as oc
    if _os.name == "nt":
        import pytest
        pytest.skip("yalnız Linux/macOS")
    win = tmp_path / "openfoam"
    (win / "bin").mkdir(parents=True)
    (win / "OpenFOAM-v2106.cmd").write_text("")
    called = []

    class FI:
        @staticmethod
        def detect(root):
            called.append(root)
            return ("win", root)
    fs = SimpleNamespace(foamenv=SimpleNamespace(FoamInstallation=FI))
    monkeypatch.setattr(oc, "foam_root_candidates", lambda s: [win])
    monkeypatch.setattr(oc, "_linux_installation", lambda s: "linux")
    assert oc.find_installation(None, fs) == "linux" and called == []


def test_external_model_keeps_schema(tmp_path):
    """Sürüm numarası atılsaydı MiHAD'da seçilen "keep all" / ASCII her kurulumda yeni varsayılana dönerdi."""
    import json
    from types import SimpleNamespace
    from workbench.engines.setup_oscar import OscarSetupEngine
    model = {"schema": 3, "run": {"retain_files": 0, "write_format": "ascii"}, "models": {}}
    f = tmp_path / "foamstudio.json"
    f.write_text(json.dumps(model))
    ctx = SimpleNamespace(cell=SimpleNamespace(settings={"model": {}}), workdir=tmp_path, log=lambda s: None)
    OscarSetupEngine()._adopt_external_model(ctx, f)
    assert ctx.cell.settings["model"] == model
