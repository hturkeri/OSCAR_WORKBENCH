"""Run a local automatic mesh update using the main Workbench and its saved settings."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import threading
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT.parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(1, str(ROOT))
sys.path.append(str(APP / ".venv/Lib/site-packages"))
from workbench.core.settings import WorkbenchSettings
from workbench.engines import mesh_polymesher as mesh
from review15 import pm_gate


def main():
    assert Path(mesh.__file__).resolve() == APP / "workbench/engines/mesh_polymesher.py"
    settings = WorkbenchSettings.load()
    engine = mesh.PolyMesherEngine()
    backend = Path(engine.backend(NS(settings=settings))).resolve()
    print("Workbench", mesh.__file__, "backend", backend, mesh.mesher_version(str(backend)))
    assert backend == ROOT / "polyMesher.exe", "Check custom POLYMESHER or mesher_dir"
    assert hashlib.sha256(backend.read_bytes()).digest() == hashlib.sha256((ROOT / "quality/build/polyMesher.exe").read_bytes()).digest()
    for cfg in ("box", "boru_first"):
        lines = (ROOT / "review15/run" / (cfg + ".cfg")).read_text(encoding="ascii", errors="ignore").splitlines()
        step = next(x.split()[1] for x in lines if x.startswith("geometry "))
        template = [x for x in lines if not x.startswith(("geometry ", "output ", "patch ", "#"))]
        zones = [dict(name=t[1], type=t[3], faces=list(map(int, t[5:])))
                 for t in (line.split() for line in lines if line.startswith("patch "))]
        template.extend(["threads 2", "tetThreads 1"])
        src = NS(type=mesh.CellType.GEOMETRY, settings={}, outputs={"step": str(ROOT / "review15/run" / step)})
        with tempfile.TemporaryDirectory() as tmp:
            wd = Path(tmp)
            logs = []
            ctx = NS(settings=settings, inputs=[src], params={}, cancel=threading.Event(),
                     workdir=wd, log=logs.append,
                     cell=NS(settings={"cfg_text": "\n".join(template), "fluent": True,
                                       "zones": zones, "patch_mode": "faces"}))
            result = engine.update(ctx)
            assert result.ok, (result, logs[-10:])
            case = wd / "foamCase"
            assert (wd / "mesh.msh").stat().st_size > 0
            record = json.loads((case / "polyMesher_kayit.json").read_text(encoding="utf-8-sig"))
            assert record["qualityFinish"]["status"] in ("accepted","clean")
            if cfg == "boru_first":
                assert any('"columns":2296' in line for line in logs)
            report = pm_gate.check(case, wd / "audit")
            print(cfg, report["status"], report["metrics"], [x for x in logs if "[QUALITY finish]" in x])
            assert report["status"] == "PASS", report["reasons"]


if __name__ == "__main__":
    main()
