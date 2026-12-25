"""Check a local single-region OpenFOAM case. Exit 0 PASS, 1 FAIL, 2 ERROR."""
import hashlib
import json
import math
import uuid
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

def evaluate(rc, text):
    if rc or "FOAM FATAL" in text or not re.search(r"(?m)^End\s*$", text):
        return 2
    if re.search(r"(?m)^\s*Failed \d+ mesh checks?\.",text):
        return 1
    return 0 if re.search(r"(?m)^\s*Mesh OK\.\s*$",text) else 2


ROOT=Path(__file__).resolve().parent
NATIVE=ROOT.parent/("polyMesher.exe" if os.name=="nt" else "polyMesher")
BACKEND=NATIVE
if not BACKEND.is_file():
    BACKEND=ROOT/"mesher6.exe"
os.environ["PATH"]=str(ROOT.parent)+os.pathsep+os.environ.get("PATH","")
FOAM=ROOT.parents[1]/"mihad_corrected/openfoam"

def validator(backend,generated):
    # For native output and imported cases the independent gate is read-only.
    if not generated or Path(backend).resolve()==NATIVE.resolve():
        return check
    from stage_repair import check_stage
    return check_stage

LIMITS={"maxNonOrtho":70,"maxSkewness":4,"minDeterminant":0.001,"minWeight":0.05,"minVolume":0}
PATTERNS={"maxNonOrtho":"Mesh non-orthogonality Max:", "maxSkewness":"Max skewness =",
          "minDeterminant":r"Cell determinant .*?minimum:", "minWeight":"Face interpolation weight .*?minimum:",
          "minVolume":"Min volume ="}

def digest(src):
    h=hashlib.sha256()
    for name in ("points","faces","owner","neighbour","boundary","cellZones","pointZones","faceZones"):
        if (src/(name+".gz")).exists():
            raise ValueError("Compressed mesh files unsupported")
        p=src/name
        if not p.is_file():continue
        h.update((name+":"+str(p.stat().st_size)+":").encode())
        with p.open("rb") as f:
            for block in iter(lambda:f.read(1048576),b""):h.update(block)
    return h.hexdigest()

def read_set(p):
    s=p.read_text(encoding="ascii")
    kind=re.search(r"class\s+((?:cell|face|point)Set);",s)[1]
    m=re.search(r"(?m)^\s*(\d+)\s*\(([^)]*)\)",s)
    ids=list(map(int,m[2].split()))
    if len(ids)!=int(m[1]):raise ValueError("Incomplete set "+p.name)
    return kind,ids

def assess(text,report):
    for key,pattern in PATTERNS.items():
        match=re.search(pattern+r"\s*([^\s]+)",text)
        if not match:raise ValueError("Missing metric "+key)
        x=float(match[1].removesuffix(",").removesuffix("."))
        if not math.isfinite(x):raise ValueError("Nonfinite "+key)
        report["metrics"][key]=x
        if (x>LIMITS[key] if key.startswith("max") else x<LIMITS[key]) or (key=="minVolume" and x<=0):
            report["reasons"].append(f"{key} = {x}")
    for mark in ("Face pyramids OK.","Face tets OK.","Cell volumes OK."):
        if mark not in text:report["reasons"].append("Eksik kontrol / hata: "+mark)
    for line in text.splitlines():
        if line.strip().startswith("***"):report["reasons"].append(line.strip())
    for name in ("concaveCells","lowQualityTetFaces"):
        if report["sets"].get(name,{}).get("count"):report["reasons"].append(name)

def check(case,out=None,foam=FOAM):
    case=Path(case).resolve()
    folder=Path(out or case.parent/"mesh_checks").resolve()/(time.strftime("%Y%m%d_%H%M%S_")+uuid.uuid4().hex[:8])
    folder.mkdir(parents=True)
    report=dict(case=str(case),path=str(folder/"report.json"),status="ERROR",limits=LIMITS,
                metrics={},checks={},sets={},reasons=[],foam=str(foam))
    start=time.monotonic()
    try:
        status=_execute(argparse.Namespace(case=case,foam=Path(foam)),folder,report)
        if status!=2:report["status"]="FAIL" if status or report["reasons"] else "PASS"
    except Exception as exc:
        report["reasons"].append(str(exc))
    report["seconds"]=round(time.monotonic()-start,3)
    (folder/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    return report

def summary(r):
    if "candidate" in r:
        return "Aday reddedildi: "+r["candidate"]+"\n"+summary({k:v for k,v in r.items() if k!="candidate"})
    return "checkMesh "+r["status"]+" | "+" ".join(k+"="+str(v["count"]) for k,v in r["sets"].items())+" "+ " / ".join(r["reasons"][:3])+"\n"+r["path"]

def _execute(a,out,report):
    src=a.case.resolve()/"constant"/"polyMesh"
    names=["points","faces","owner","neighbour","boundary"]
    if not all((src/f).is_file() for f in names):
        raise ValueError("Expected an uncompressed polyMesher case with constant/polyMesh files")
    report["sha256"]=digest(src)
    env=os.environ.copy()
    if a.foam:
        root=a.foam.resolve()
        binary=root/"bin"/"checkMesh.exe"
        env.update(WM_PROJECT="OpenFOAM",WM_PROJECT_VERSION="v2106",WM_PROJECT_DIR=str(root),
                   WM_OPTIONS="win64MingwDPInt32Opt",WM_PRECISION_OPTION="DP",WM_LABEL_SIZE="32",
                   WM_MPLIB="MSMPI",FOAM_MPI="msmpi",MSMPI_BIN=str(root/"mpi/bin")+os.sep,
                   FOAM_ETC=str(root/"etc"),FOAM_LIBBIN=str(root/"bin"),FOAM_APPBIN=str(root/"bin"),
                   FOAM_USER_LIBBIN=str(root/"bin"),FOAM_USER_APPBIN=str(root/"bin"),
                   PATH=os.pathsep.join([str(root/"bin"),str(root/"mpi/bin"),env.get("PATH","")]))
    else:
        exe=shutil.which("checkMesh")
        if not exe:raise ValueError("Set --foam or activate an OpenFOAM environment")
        binary=Path(exe).resolve()
    if not binary.is_file():raise ValueError("Missing checkMesh executable")

    status=0
    with tempfile.TemporaryDirectory(prefix="case_") as temp:
        case=Path(temp)
        poly=case/"constant/polyMesh"
        poly.mkdir(parents=True)
        for f in names+["cellZones","pointZones","faceZones"]:
            if (src/f).is_file():shutil.copyfile(src/f,poly/f)
        if digest(poly)!=report["sha256"]:raise ValueError("Mesh changed during copy")
        system=case/"system"
        system.mkdir()
        for key,body in {
            "controlDict":"application checkMesh;\nstartFrom startTime;\nstartTime 0;\nstopAt endTime;\nendTime 1;\ndeltaT 1;\nwriteControl timeStep;\nwriteInterval 1;\nwritePrecision 12;\n",
            "fvSchemes":"ddtSchemes { default steadyState; }\ngradSchemes { default Gauss linear; }\ndivSchemes { default none; }\nlaplacianSchemes { default Gauss linear corrected; }\ninterpolationSchemes { default linear; }\nsnGradSchemes { default corrected; }\n",
            "fvSolution":"solvers {}\n"
        }.items():
            (system/key).write_text("FoamFile\n{\n version 2.0;\n format ascii;\n class dictionary;\n object "+key+";\n}\n"+body,encoding="ascii")
        for mode,flags in [("basic",[]),("full",["-allGeometry","-allTopology"])]:
            r=subprocess.run([str(binary),"-case",case.name]+flags,env=env,cwd=case.parent,timeout=1800,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            (out/(mode+".log")).write_bytes(r.stdout)
            text=r.stdout.decode("latin1")
            code=evaluate(r.returncode,text)
            status=max(status,code)

            report["checks"][mode]=dict(exit=r.returncode,status=["PASS","FAIL","ERROR"][code],flags=flags)
            if code:report["reasons"].append(mode+" "+["PASS","FAIL","ERROR"][code])
            if (poly/"sets").exists():
                shutil.copytree(poly/"sets",out/(mode+"_sets"))
                shutil.rmtree(poly/"sets")

                for p in (out/(mode+"_sets")).iterdir():
                    kind,ids=read_set(p)
                    report["sets"][p.name]=dict(kind=kind,count=len(ids),file=mode+"_sets/"+p.name)
    if digest(src)!=report["sha256"]:raise ValueError("Mesh changed during check")
    if status!=2:assess(text,report)
    return status

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--foam",type=Path,default=FOAM)
    args=parser.parse_args()
    result=check(**vars(args))
    print(summary(result))
    sys.exit(["PASS","FAIL","ERROR"].index(result["status"]))
