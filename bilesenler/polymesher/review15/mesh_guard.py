from pathlib import Path
from workbench.engines.base import EngineError
import pm_gate

def require_mesh(ctx,case,prior=None,generated=False):
    try:
        if prior and prior["status"]=="PASS" and pm_gate.digest(Path(case)/"constant/polyMesh")==prior["sha256"]:
            ctx.log("checkMesh PASS | SHA-256 eşleşti. "+prior["path"])
            return prior
        report=pm_gate.validator(pm_gate.BACKEND,generated)(case,Path(ctx.workdir)/"mesh_checks")
    except Exception as exc:
        raise EngineError("checkMesh ERROR | "+str(exc)) from exc
    message=pm_gate.summary(report)
    ctx.log(message)
    if report["status"]!="PASS":raise EngineError(message)
    return report
