"""Check mesh or run the configured steady FGM case. Never substitutes a table."""
from pathlib import Path
import argparse, sys, subprocess, os, time, json
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from windows_runtime import NativeRuntime, preflight
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--case',type=Path,default=ROOT/'output/SydneyEtF6/axisymmetric2D');p.add_argument('--solve',action='store_true');p.add_argument('--iterations',type=int);a=p.parse_args()
    case=a.case.resolve();rt=NativeRuntime()
    if a.solve:preflight(case)
    if a.iterations is not None:
        if not a.solve or a.iterations<1:raise ValueError('--iterations requires --solve and a positive count')
        rt.dictionary(case,'system/controlDict','endTime',a.iterations)
        rt.dictionary(case,'system/controlDict','writeInterval',a.iterations)
    result={}
    for name in (['checkMesh','simpleSprayFGMFOAM'] if a.solve else ['checkMesh']):
        started=time.monotonic()
        with (case/f'log.{name}').open('w') as log:
            r=subprocess.run(rt.command(name,case),env=rt.environment(),cwd=case,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        result[name]={'returncode':r.returncode,'elapsed_s':time.monotonic()-started}
        (case/'execution.json').write_text(json.dumps(result,indent=2))
        if r.returncode:raise RuntimeError(f'{name} failed. Read log.{name}')
    print('Completed; this is not a statement of experimental validation.')
